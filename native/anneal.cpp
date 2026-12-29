// New places for the parts of a board by simulated annealing. Coordinates in mm from the upper left corner of the outline.
// The result depends on the input, the options and the seed only: work is counted in moves, never in seconds, and ln, exp and
// random numbers are made here, so every compiler gives the same places. Build without -ffast-math and -march.
//
// anneal [seed=1] [moves=2000000] [mu=1] < input > places
// Input:   width height parts nets
//          one weight per net, 0 for a net that a copper area joins
//          per part:  name name held large side x y  left top right bottom  owner owner_pad own_pad pull free pads
//                     (body relative to x y, owner -1 for none) and one line per pad: net or -1, x y relative to the part
//          columns rows of the 0.5 mm map, then its rows of 0 and 1, 1 where no part may lie
//          G i j k   parts that move as one body, any number of lines
// Output:  part x y turn, for every part that is not held. The last line of the log tells the overlap that is left.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <map>
#include <random>
#include <sstream>
#include <string>
#include <vector>
using namespace std;

constexpr double GAP=.15;        // between any two bodies
constexpr double RING=.4, FINE=1; // wanted free space around a part with six pads or more, and around a fine-pitch one
constexpr double CROWD=.3;       // price of tracks that share a 5 mm cell
constexpr double TIGHT=4;        // price of a ring that is not free
constexpr double CELL=5, BIN=8;  // mm: cells of the track estimate, bins of the search for neighbours
constexpr double WALL=.5;        // mm between a body and the outline
constexpr double LN2=0.693147180559945309;

mt19937_64 source;
double chance(){return double(source()>>11)*0x1p-53;}
int pick(size_t n){return int(chance()*int(n));}

double naturalLog(double x){
    int e; double m=frexp(x,&e);
    if(m<0.70710678118654752){m*=2;e--;}
    double t=(m-1)/(m+1),square=t*t,s=0;
    for(int k=27;k>=1;k-=2)s=s*square+double(1)/k;
    return 2*t*s+e*LN2;
}
double power(double x){
    int n=int(floor(x/LN2+.5));
    double r=x-n*LN2,s=1;
    for(int i=18;i>=1;i--)s=1+s*r/i;
    return ldexp(s,n);
}

struct Pad{int net; double x,y;};
struct Part{
    int held,large,side,owner,ownerPad,ownPad,turn=0,group=-1;
    double x,y,homeX,homeY,body[4],pull,free,ring=0;
    vector<Pad> pads; vector<int> nets;
};
struct Box{double left,top,right,bottom;};
struct Link{double x1,y1,x2,y2;};
struct Pose{double x,y; int turn;};

double width,height,mu=1,crowd=0;
int cellsX,cellsY,binsX,binsY,mapX,mapY,stamp=0;
vector<Part> parts;
vector<double> weight,netLength,demand;
vector<vector<pair<int,int>>> netPads;   // part, pad
vector<vector<Link>> links;              // the shortest tree of each net
vector<vector<int>> followers,groups,bins;
vector<Box> bodies;
vector<array<int,4>> binned;
vector<int> seen,blocked;                // blocked: sums over the map of forbidden places

[[noreturn]] void refuse(const char* why){fprintf(stderr,"anneal: %s\n",why);exit(2);}

// Quarter turns as KiCad counts them, y grows downwards.
void turned(int turn,double x,double y,double& a,double& b){
    if(turn==0)a=x,b=y;
    else if(turn==1)a=y,b=-x;
    else if(turn==2)a=-x,b=-y;
    else a=-y,b=x;
}

int binOf(double v,int n){int i=int(floor(v/BIN))+1;return i<0?0:i>=n?n-1:i;}

void moved(int i,bool first=false){
    Part& p=parts[i]; double a,b,c,d;
    turned(p.turn,p.body[0],p.body[1],a,b);
    turned(p.turn,p.body[2],p.body[3],c,d);
    Box& o=bodies[i];
    o={p.x+min(a,c),p.y+min(b,d),p.x+max(a,c),p.y+max(b,d)};
    double g=p.ring+GAP;
    array<int,4> now{binOf(o.left-g,binsX),binOf(o.top-g,binsY),binOf(o.right+g,binsX),binOf(o.bottom+g,binsY)};
    array<int,4>& old=binned[i];
    if(!first&&now==old)return;
    if(!first)for(int y=old[1];y<=old[3];y++)for(int x=old[0];x<=old[2];x++){
        vector<int>& bin=bins[y*binsX+x];
        bin.erase(find(bin.begin(),bin.end(),i));
    }
    old=now;
    for(int y=now[1];y<=now[3];y++)for(int x=now[0];x<=now[2];x++)bins[y*binsX+x].push_back(i);
}

void padAt(int i,int j,double& x,double& y){
    const Part& p=parts[i];
    turned(p.turn,p.pads[j].x,p.pads[j].y,x,y);
    x+=p.x;y+=p.y;
}

// Track estimate: every link takes both of its L-shaped ways, half a track each. A cell costs the square of its tracks.
void lay(double x1,double y1,double x2,double y2,double amount){
    if(x1>x2)swap(x1,x2);
    if(y1>y2)swap(y1,y2);
    bool flat=x2>x1;
    double a=flat?x1:y1,b=flat?x2:y2;
    int last=(flat?cellsY:cellsX)-1,row=int((flat?y1:x1)/CELL);
    row=row<0?0:row>last?last:row;
    for(int c=max(0,int(a/CELL));c<(flat?cellsX:cellsY)&&c*CELL<b;c++){
        double part=min(b,(c+1)*CELL)-max(a,c*CELL);
        if(part<=0)continue;
        double& d=demand[flat?row*cellsX+c:c*cellsX+row];
        double now=d+amount*part/CELL;
        crowd+=now*now-d*d;
        d=now;
    }
}
void layNet(int n,double sign){
    for(const Link& l:links[n]){
        lay(l.x1,l.y1,l.x2,l.y1,sign/2);
        lay(l.x2,l.y1,l.x2,l.y2,sign/2);
        lay(l.x1,l.y1,l.x1,l.y2,sign/2);
        lay(l.x1,l.y2,l.x2,l.y2,sign/2);
    }
}

// The shortest tree over the pads of a net, in Manhattan distance.
void tree(int n){
    static vector<double> x,y,best; static vector<int> from;
    const auto& pads=netPads[n];
    int m=int(pads.size());
    links[n].clear();netLength[n]=0;
    if(m<2)return;
    if(int(x.size())<m){x.resize(m);y.resize(m);best.resize(m);from.resize(m);}
    for(int i=0;i<m;i++){padAt(pads[i].first,pads[i].second,x[i],y[i]);best[i]=1e18;from[i]=0;}
    int last=0;best[0]=-1;
    for(int k=1;k<m;k++){
        int next=-1;
        for(int i=0;i<m;i++)if(best[i]>=0){
            double d=fabs(x[i]-x[last])+fabs(y[i]-y[last]);
            if(d<best[i])best[i]=d,from[i]=last;
            if(next<0||best[i]<best[next])next=i;
        }
        netLength[n]+=best[next];
        links[n].push_back({x[from[next]],y[from[next]],x[next],y[next]});
        best[next]=-1;last=next;
    }
}

bool away(const Part& p){return !p.held&&(p.turn||fabs(p.x-p.homeX)>=1e-4||fabs(p.y-p.homeY)>=1e-4);}
double overlap(const Box& a,const Box& b){
    double x=min(a.right,b.right)-max(a.left,b.left)+GAP,y=min(a.bottom,b.bottom)-max(a.top,b.top)+GAP;
    return x>1e-6&&y>1e-6?x*y+.5*min(x,y)+.5:0;
}
// How much of the wanted ring is taken. A capacitor may stand in the ring of its own chip.
double squeezed(int i,int j){
    double g=max(parts[j].owner==i?0:parts[i].ring,parts[i].owner==j?0:parts[j].ring);
    if(g<=0)return 0;
    const Box& a=bodies[i]; const Box& b=bodies[j];
    double x=min(a.right,b.right)-max(a.left,b.left)+g,y=min(a.bottom,b.bottom)-max(a.top,b.top)+g;
    return x>0&&y>0?min(min(x,y),g)*max(x,y)/g:0;
}
void between(int i,int j,double& hard,double& soft){
    const Part& a=parts[i]; const Part& b=parts[j];
    if(!(a.side&b.side)||(a.held&&b.held)||(a.group>=0&&a.group==b.group))return;
    double h=overlap(bodies[i],bodies[j]);
    if(h>0&&(away(a)||away(b)))hard+=h;  // two parts where the user has put them are no conflict
    if(a.ring>0||b.ring>0)soft+=squeezed(i,j);
}
// Forbidden places below the part and what of it reaches past the outline.
double outside(int i){
    if(!away(parts[i]))return 0;
    const Box& b=bodies[i];
    auto low=[](double v,int n){int k=int(floor(v*2+1e-9));return k<0?0:k>n?n:k;};
    auto high=[](double v,int n){int k=int(ceil(v*2-1e-9));return k<0?0:k>n?n:k;};
    double s=0;
    int x0=low(b.left,mapX),y0=low(b.top,mapY),x1=high(b.right,mapX),y1=high(b.bottom,mapY),row=mapX+1;
    if(x1>x0&&y1>y0){
        int cells=blocked[y1*row+x1]-blocked[y0*row+x1]-blocked[y1*row+x0]+blocked[y0*row+x0];
        if(cells)s+=cells*.25+.5;
    }
    double past=max(0.,WALL-b.left)+max(0.,WALL-b.top)+max(0.,b.right-width+WALL)+max(0.,b.bottom-height+WALL);
    return s+past*20;
}
void conflicts(int i,double& hard,double& soft){
    hard+=outside(i);
    const auto& a=binned[i];
    stamp++;seen[i]=stamp;
    for(int y=a[1];y<=a[3];y++)for(int x=a[0];x<=a[2];x++)for(int j:bins[y*binsX+x])
        if(seen[j]!=stamp){seen[j]=stamp;between(i,j,hard,soft);}
}
const double STEEP=8;  // how many times dearer a tie gets past its free length
double pulled(int i){
    const Part& p=parts[i];
    if(p.owner<0)return 0;
    double a,b,c,d;
    padAt(i,p.ownPad,a,b);padAt(p.owner,p.ownerPad,c,d);
    double far=sqrt((a-c)*(a-c)+(b-d)*(b-d));
    return p.pull*(far+STEEP*max(0.,far-p.free));
}
double unrest(int i){
    const Part& p=parts[i];
    if(!away(p))return 0;
    return mu*(1+min(1.,(fabs(p.x-p.homeX)+fabs(p.y-p.homeY))/20));
}

void report(const char* when){
    double length=0,hard=0,soft=0,ties=0;
    int count=0,n=int(parts.size());
    for(size_t i=0;i<weight.size();i++)length+=weight[i]*netLength[i];
    for(int i=0;i<n;i++){
        double h=0,s=0,wall=outside(i);
        conflicts(i,h,s);
        hard+=(h-wall)/2+wall;soft+=s/2;ties+=pulled(i);count+=away(parts[i]);
    }
    fprintf(stderr,"%s length %.0f crowd %.0f ties %.0f overlap %.3f ring %.1f moved %d cost %.1f\n",
            when,length,crowd,ties,hard,soft,count,length+.5*crowd+ties);
}

void load(istream& in){
    int n,m;
    if(!(in>>width>>height>>n>>m)||!(width>0)||!(height>0)||width>5000||height>5000||n<1||m<0||n>100000||m>100000)refuse("wrong size of the board");
    weight.resize(m);
    for(double& w:weight)if(!(in>>w))refuse("a net has no weight");
    netPads.resize(m);links.resize(m);netLength.resize(m);followers.resize(n);
    for(int i=0;i<n;i++){
        Part p; string tag; int count,number;
        if(!(in>>tag>>number>>p.held>>p.large>>p.side>>p.x>>p.y>>p.body[0]>>p.body[1]>>p.body[2]>>p.body[3]
             >>p.owner>>p.ownerPad>>p.ownPad>>p.pull>>p.free>>count)||tag!="P"||number!=i||count<0||p.owner>=n)refuse("wrong part");
        p.homeX=p.x;p.homeY=p.y;
        for(int j=0;j<count;j++){
            Pad pad;
            if(!(in>>pad.net>>pad.x>>pad.y)||pad.net>=m)refuse("wrong pad");
            p.pads.push_back(pad);
            if(pad.net>=0&&weight[pad.net]>0){
                netPads[pad.net].push_back({i,j});
                if(find(p.nets.begin(),p.nets.end(),pad.net)==p.nets.end())p.nets.push_back(pad.net);
            }
        }
        if(count>=6){
            double pitch=1e9;
            for(int a=0;a<count;a++)for(int b=0;b<a;b++)if(p.pads[a].net!=p.pads[b].net)
                pitch=min(pitch,fabs(p.pads[a].x-p.pads[b].x)+fabs(p.pads[a].y-p.pads[b].y));
            p.ring=pitch<.82?FINE:RING;
        }
        if(p.owner>=0)followers[p.owner].push_back(i);
        parts.push_back(p);
    }
    for(const Part& p:parts)if(p.owner>=0&&(p.ownPad<0||p.ownPad>=int(p.pads.size())||p.ownerPad<0||p.ownerPad>=int(parts[p.owner].pads.size())))refuse("wrong owner");
    if(!(in>>mapX>>mapY)||mapX<1||mapY<1||mapX>10000||mapY>10000)refuse("wrong map");
    int row=mapX+1;
    blocked.assign(size_t(row)*(mapY+1),0);
    for(int j=0;j<mapY;j++){
        string cells;
        if(!(in>>cells)||int(cells.size())!=mapX)refuse("wrong map");
        for(int i=0;i<mapX;i++)blocked[(j+1)*row+i+1]=(cells[i]=='1')+blocked[j*row+i+1]+blocked[(j+1)*row+i]-blocked[j*row+i];
    }
    string line;
    getline(in,line);
    while(getline(in,line)){
        istringstream words(line); string tag; int k; vector<int> group;
        if(!(words>>tag))continue;
        if(tag!="G")refuse("unknown line");
        while(words>>k){
            if(k<0||k>=n)refuse("wrong group");
            if(!parts[k].held&&parts[k].group<0&&find(group.begin(),group.end(),k)==group.end())group.push_back(k);
        }
        if(group.size()<2)continue;
        for(int part:group)parts[part].group=int(groups.size());
        groups.push_back(group);
    }
}

void prepare(){
    size_t n=parts.size();
    cellsX=int(ceil(width/CELL));cellsY=int(ceil(height/CELL));
    demand.assign(size_t(cellsX)*cellsY,0);
    binsX=int(width/BIN)+4;binsY=int(height/BIN)+4;
    bins.resize(size_t(binsX)*binsY);
    binned.resize(n);bodies.resize(n);seen.assign(n,0);
    for(size_t i=0;i<n;i++)moved(int(i),true);
    for(size_t i=0;i<weight.size();i++){tree(int(i));layNet(int(i),1);}
}

void anneal(int64_t total,const vector<int>& loose,const vector<int>& large){
    const double hot=max(8.,min(width,height)*.9),cold=.15,mild=hot*.05+1,strict=300;
    double heat=hot,price=mild,reach=0;
    vector<int> chosen,nets;                  // what moves now and the nets that change with it
    vector<char> inChosen(parts.size(),0),inNets(weight.size(),0);
    vector<Pose> before; vector<vector<Link>> oldLinks; vector<double> oldLength;

    auto add=[&](int i){if(!inChosen[i]&&!parts[i].held){inChosen[i]=1;chosen.push_back(i);}};
    // A part with its row, and a chip often with its capacitors.
    auto body=[&](int i){
        size_t start=chosen.size();
        if(parts[i].group>=0)for(int k:groups[parts[i].group])add(k);
        else add(i);
        if(parts[i].large&&chance()<.6){
            size_t stop=chosen.size();
            for(size_t q=start;q<stop;q++)for(int k:followers[chosen[q]])if(parts[k].group<0)add(k);
        }
        return start;
    };
    // Everything about the chosen parts except their nets.
    auto standing=[&]{
        double hard=0,soft=0,ties=0,twice=0,twiceSoft=0;
        for(int i:chosen)conflicts(i,hard,soft);
        for(size_t a=0;a<chosen.size();a++)for(size_t b=0;b<a;b++)between(chosen[a],chosen[b],twice,twiceSoft);
        for(int i:chosen){
            ties+=pulled(i)+unrest(i);
            for(int k:followers[i])if(!inChosen[k])ties+=pulled(k);
        }
        return price*(hard-twice)+TIGHT*(soft-twiceSoft)+ties;
    };
    auto middle=[&](size_t from,size_t to,double& x,double& y){
        Box b{1e9,1e9,-1e9,-1e9};
        if(parts[chosen[from]].group<0)to=from+1;
        for(size_t q=from;q<to;q++){
            const Box& r=bodies[chosen[q]];
            b={min(b.left,r.left),min(b.top,r.top),max(b.right,r.right),max(b.bottom,r.bottom)};
        }
        x=(b.left+b.right)/2;y=(b.top+b.bottom)/2;
    };
    // Turn and shift as one body. The first part snaps to the grid of its own old place and the others follow exactly.
    auto shift=[&](size_t from,size_t to,int turn,double dx,double dy){
        double cx,cy;
        middle(from,to,cx,cy);
        for(size_t q=from;q<to;q++){
            Part& p=parts[chosen[q]];
            if(turn){
                double a,b;
                turned(turn,p.x-cx,p.y-cy,a,b);
                p.x=cx+a;p.y=cy+b;p.turn=(p.turn+turn)%4;
            }
            p.x+=dx;p.y+=dy;
        }
        const Part& lead=parts[chosen[from]];
        double grid=lead.large?.5:.25;
        double ex=lead.homeX+floor((lead.x-lead.homeX)/grid+.5)*grid-lead.x,ey=lead.homeY+floor((lead.y-lead.homeY)/grid+.5)*grid-lead.y;
        for(size_t q=from;q<to;q++)parts[chosen[q]].x+=ex,parts[chosen[q]].y+=ey;
    };

    for(int64_t step=0;step<total;step++){
        if(!(step&255)){
            double done=double(step)/total;
            heat=hot*power(naturalLog(cold/hot)*min(1.,done/.95));
            price=mild*power(naturalLog(strict/mild)*min(1.,done/.55));
            reach=max(1.,min(width,height)*.6*(1-done)*(1-done));
        }
        for(int i:chosen)inChosen[i]=0;
        chosen.clear();
        double which=chance();
        int first=which<.35&&large.size()?large[pick(large.size())]:loose[pick(loose.size())],other=-1;
        size_t from=body(first),to=chosen.size(),from2=to,to2=to;
        double kind=chance();
        bool home=kind<.05,swapping=false;
        if(!home&&chance()<.25&&parts[first].group<0){
            const vector<int>& list=parts[first].large?large:loose;
            for(int tries=0;tries<20;tries++){
                other=list[pick(list.size())];
                if(!inChosen[other]&&parts[other].large==parts[first].large&&parts[other].group<0)break;
                other=-1;
            }
            if(other>=0){from2=body(other);to2=chosen.size();swapping=true;}
        }
        for(int n:nets)inNets[n]=0;
        nets.clear();
        for(int i:chosen)for(int n:parts[i].nets)if(!inNets[n]){inNets[n]=1;nets.push_back(n);}

        double stood=standing(),wires=0;
        for(int n:nets)wires+=weight[n]*netLength[n];
        double cost=stood+CROWD*crowd+wires,allowed=-heat*naturalLog(chance()+1e-300),oldCrowd=crowd;
        before.clear();
        for(int i:chosen)before.push_back({parts[i].x,parts[i].y,parts[i].turn});

        if(home)for(int i:chosen)parts[i].x=parts[i].homeX,parts[i].y=parts[i].homeY,parts[i].turn=0;
        else if(swapping){
            double x,y,x2,y2;
            middle(from,to,x,y);middle(from2,to2,x2,y2);
            int turn=chance()<.3?1+pick(3):0,turn2=chance()<.3?1+pick(3):0;
            shift(from,to,turn,x2-x,y2-y);
            shift(from2,to2,turn2,x-x2,y-y2);
        }else{
            double u=chance(),dx=0,dy=0;
            int turn=u<.25?1+pick(3):0;
            if(u>.15){dx=(chance()*2-1)*reach;dy=(chance()*2-1)*reach;}
            shift(from,to,turn,dx,dy);
        }
        for(int i:chosen)moved(i);
        auto back=[&]{
            for(size_t q=0;q<chosen.size();q++){
                Part& p=parts[chosen[q]];
                p.x=before[q].x;p.y=before[q].y;p.turn=before[q].turn;
                moved(chosen[q]);
            }
        };
        double stands=standing();
        // Not even much shorter nets could pay for this, so do not measure them.
        if(stands-stood>allowed+.7*wires){back();continue;}
        if(oldLinks.size()<nets.size())oldLinks.resize(nets.size());
        oldLength.clear();
        for(size_t q=0;q<nets.size();q++){
            int n=nets[q];
            layNet(n,-1);
            swap(oldLinks[q],links[n]);oldLength.push_back(netLength[n]);
            tree(n);
            layNet(n,1);
        }
        double now=stands+CROWD*crowd;
        for(int n:nets)now+=weight[n]*netLength[n];
        if(now-cost<=allowed)continue;
        for(size_t q=0;q<nets.size();q++){
            int n=nets[q];
            layNet(n,-1);
            swap(links[n],oldLinks[q]);netLength[n]=oldLength[q];
            layNet(n,1);
        }
        crowd=oldCrowd;
        back();
    }
}

// A single part that still overlaps goes to the cheapest free place. Returns how many did.
int repair(const vector<int>& loose){
    int count=0;
    for(int pass=0;pass<6;pass++){
        bool any=false;
        for(int i:loose){
            Part& p=parts[i];
            double hard=0,soft=0;
            if(p.group>=0)continue;
            conflicts(i,hard,soft);
            if(hard<=0)continue;
            any=true;
            Part keep=p; double best=1e300; Pose found{};
            auto cost=[&]{
                double e=pulled(i)+unrest(i);
                for(int k:followers[i])e+=pulled(k);
                for(int n:p.nets){
                    auto old=links[n]; double length=netLength[n];
                    tree(n);
                    e+=weight[n]*netLength[n];
                    links[n]=old;netLength[n]=length;
                }
                return e;
            };
            for(int turn=0;turn<4;turn++){
                p.turn=turn;
                for(double y=keep.homeY-floor(keep.homeY/.5)*.5;y<height;y+=.5)for(double x=keep.homeX-floor(keep.homeX/.5)*.5;x<width;x+=.5){
                    p.x=x;p.y=y;
                    moved(i);
                    double h=outside(i),s=0;
                    if(h>0)continue;
                    conflicts(i,h,s);
                    if(h>0)continue;
                    double e=cost()+TIGHT*s;
                    if(e<best){best=e;found={x,y,turn};}
                }
            }
            if(best<1e299){p.x=found.x;p.y=found.y;p.turn=found.turn;count++;}
            else p=keep;
            moved(i);
            for(int n:p.nets){layNet(n,-1);tree(n);layNet(n,1);}
        }
        if(!any)break;
    }
    return count;
}

int main(int count,char** args){
    map<string,double> options{{"seed",1},{"moves",2e6},{"mu",1}};
    for(int i=1;i<count;i++){
        const char* sign=strchr(args[i],'=');
        if(!sign||!options.count(string(args[i],sign-args[i])))refuse("options are seed=, moves= and mu=");
        char* end; double value=strtod(sign+1,&end);
        if(end==sign+1||*end||!(value>=0)||value>1e12)refuse("wrong value of an option");
        options[string(args[i],sign-args[i])]=value;
    }
    mu=options["mu"];
    source.seed(uint64_t(options["seed"]));
    ios::sync_with_stdio(false);
    load(cin);
    prepare();
    vector<int> loose,large;
    for(size_t i=0;i<parts.size();i++)if(!parts[i].held){loose.push_back(int(i));if(parts[i].large)large.push_back(int(i));}
    if(loose.empty())refuse("nothing may move");
    report("start");
    anneal(int64_t(options["moves"]),loose,large);
    report("annealed");
    if(int n=repair(loose))fprintf(stderr,"repaired %d\n",n);
    report("end");
    for(int i:loose)printf("%d %.6f %.6f %d\n",i,parts[i].x+0.0,parts[i].y+0.0,parts[i].turn*90);
    return fflush(stdout)||ferror(stdout)?2:0;
}
