// Standalone 2-layer negotiated-congestion router. Coordinates in 50 um ticks.
// Keep the same path format as the two-layer prototype: F=0, B=2, via=3.
#include <bits/stdc++.h>
#include "grid_outline.h"
#include "drilled.h"
#include "area.h"
using namespace field;
using namespace std;
constexpr double pitch=.05, eps=1e-6;
int X(int p){return p%W;}
int Y(int p){return p%N/W;}
int at(int x,int y,int z){return x+W*y+N*z;}
int oct(int p,int q){
    int x=abs(X(p)-X(q)), y=abs(Y(p)-Y(q));
    return 10*max(x,y)+4*min(x,y);
}
struct Cell { int stop=0,used=0,hist=0;
#ifdef GRID2_RELIEF
    int thermal=0;
#endif
};
struct Pad { int p; bool thru; string ref; };
#include "trial.h"
struct Net {
    int id, score=0;
    string name;
    int priority=0; vector<Pad> pads;
    vector<int> tree,painted;
    vector<vector<int>> paths;
};
vector<Net> nets;
vector<Cell> grid;
vector<int> dist0,pre,goal,mark;
int stamp,penalty;
double leftEdge,rightEdge,topEdge,bottomEdge;
double radius,viaRadius,drillRadius,gap,edge;
int widthUm,passLimit;

void forbid(Cell &c,int id){
    if(!c.stop)c.stop=id;
    else if(c.stop!=id)c.stop=-1;
}

#include "grid2_steps.h"
#include "grid2_barrier.h"
#include "grid2_room.h"
#if defined(GRID2_RECOVERY) && defined(GRID2_RELIEF)
#include "grid2_copper.h"
#endif
// Fixed segments (including board edges) and conservative pad rectangles.
void shape(int id,int layer,double x,double y,double u,double v,double r,bool rect,bool pad=false){
    double dx=u-x,dy=v-y,s=dx*dx+dy*dy;
    double spacing=id==-2?edge:gap;
    int span=ceil((r+max({spacing,.15})+max(radius,viaRadius)+.01)/pitch);
    for(int j=max(0,int(min(y,v))-span);j<=min(H-1,int(max(y,v))+span);j++)
    for(int i=max(0,int(min(x,u))-span);i<=min(W-1,int(max(x,u))+span);i++){
        double t=s?clamp(((i-x)*dx+(j-y)*dy)/s,0.,1.):0;
        double a=rect?clamp(double(i),x,u):x+t*dx;
        double b=rect?clamp(double(j),y,v):y+t*dy;
        double d=hypot(a-i,b-j)*pitch-r;
        int p=at(i,j,0);
        // Keep a drill away from every SMD pad, even on the same net.
        if((rect||pad) && d<max(drillRadius+.09,layer==3?viaRadius:0.)-eps)
            grid[p+3*N].stop=-1;
        if(d<max(spacing,layer==3?.15:0.)+viaRadius-eps)
            forbid(grid[p+3*N],id);
        double margin=rect && a!=i && b!=j?.004:0;
        if(d<max(spacing,layer==3?.125:0.)+radius+margin-eps)
            for(int l:{0,2})if(layer==3||layer==l)forbid(grid[p+l*N],id);
    }
    barrier::keep(id,layer,x,y,u,v,r,rect);
    const double reach=(max(spacing,layer==3?.125:0.)+radius-eps+r)/pitch;
    room::keep(id,layer,{x,y,u,v,r+max(spacing,layer==3?.125:0.)-gap},rect);
    if(!rect){
        steps::around(x,y,reach,id,layer);
        if(s)steps::around(u,v,reach,id,layer);
    }else if(reach<3.1) // else the margin at the corners is enough
        for(double a:{x,u})for(double b:{y,v})steps::around(a,b,reach,id,layer);
}

vector<int> stencil[4];
void init(){
    for(int l:{0,2,3})for(int h:{0,2,3})if(h==3||l==3||h==l){
        double d=(l==3?viaRadius:radius)+(h==3?viaRadius:radius)+max(gap,l==3&&h==3?.125:0.);
        int span=ceil(d/pitch);
        for(int j=-span;j<=span;j++)for(int i=-span;i<=span;i++)
            // Half a diagonal step lies between two nodes.
            if(hypot(i,j)*pitch<d-eps||((l!=3||h!=3)&&between(i,j,(d-eps)/pitch)))stencil[l].push_back(i+W*j+N*(h-l));
    }
    for(int p=0;p<N;p++){
        double d=min({(X(p)+originX)*pitch-leftEdge,rightEdge-(X(p)+originX)*pitch,
                      (Y(p)+originY)*pitch-topEdge,bottomEdge-(Y(p)+originY)*pitch});
        for(int l:{0,2,3})
            if(d<edge+(l==3?viaRadius:radius)-eps)grid[p+l*N].stop=-1;
    }
}
void paint(Net &n,int val){
    for(int p:n.painted)for(int off:stencil[p/N])
        if(unsigned(p+off)<M)grid[p+off].used+=val;
    room::paint(n.painted,n.id,val);
}
struct Step {
    int p,g,f;
    bool operator<(const Step &b)const{return f==b.f?g<b.g:f>b.f;}
};
#ifdef GRID2_FAST
#include "grid2_astar.h"
#endif
int cost(Cell c,int m){return c.hist+(c.used?m:0);}
bool ok(Cell c,int id){return !c.stop||c.stop==id;}
#ifdef GRID2_R4
#include "grid2_reach.h"
#endif
#ifdef GRID2_ESCAPE
#include "grid2_escape.h"
#endif

#ifdef GRID2_RELIEF
#include "grid2_thermal.h"
#endif
// Costs that only express a preference. They never count as a conflict.
int soft(int p,int id){
    int w=room::extra(p,id);
#ifdef GRID2_RELIEF
    w+=relief::extra(p,id);
#endif
    return w;
}
#ifdef GRID2_BAND
#include "grid2_accel.h"
#endif

// Grow the tree from the nearest remaining pad. No implicit ground plane.
bool route(Net &n){
    n.tree.clear();n.paths.clear();n.painted.clear();
    vector<Pad> pads=n.pads;
    vector<int> vias;
    vector<int> nearest(pads.size(),INT_MAX);
    size_t scanned=0;
    auto add=[&](Pad a){
        if(a.thru)for(int l:{0,2}){
            int p=a.p%N+l*N;
#ifdef GRID2_R4
            if(!ok(grid[p],n.id))continue;
#endif
            n.tree.push_back(p);
        }
        else n.tree.push_back(a.p);
    };
    add(pads.back());pads.pop_back();
    while(!pads.empty()){
        int ix=0,dd=INT_MAX;
        for(int j=0;j<int(pads.size());j++){
            for(size_t k=scanned;k<n.tree.size();k++){
                int p=n.tree[k];
                int d=oct(p,pads[j].p)+(pads[j].thru||p/N==pads[j].p/N?0:180);
                nearest[j]=min(nearest[j],d);
            }
            if(nearest[j]<dd){dd=nearest[j];ix=j;}
        }
        scanned=n.tree.size();
        nearest.erase(nearest.begin()+ix);
        Pad a=pads[ix];pads.erase(pads.begin()+ix);
        int end=-1;
#ifdef GRID2_FAST
        static const string mode=getenv("PCB_ASTAR")?getenv("PCB_ASTAR"):"";
#ifdef GRID2_RELIEF
        const bool adaptive=mode=="adaptive";
#else
        constexpr bool adaptive=false;
#endif
        bool limited=mode=="area"||mode=="all";
        const bool prune=adaptive||mode=="reopen"||mode=="all";
        auto search=[&](auto& q,bool local,bool reduce){
#endif
        ++stamp;
#ifndef GRID2_FAST
        priority_queue<Step> q;
#endif
        auto push=[&](int p,int prev,int g){
            if(mark[p]==stamp&&g>=dist0[p])return;
            int h=oct(p,a.p)+(a.thru||p/N==a.p/N?0:180);
#ifdef GRID2_FAST
            if(reduce&&mark[p]==-stamp&&
#ifdef GRID2_RELIEF
               (adaptive?dist0[p]-g<=relief::threshold(p,dd,penalty):fastpath::skip(dist0[p],g))
#else
               fastpath::skip(dist0[p],g)
#endif
               ){
                if(g<dist0[p])++fastpath::stats.suppressed;
                return;
            }
            if(local&&fastpath::outside(h,g,dd)){++fastpath::stats.clipped;return;}
#endif
            mark[p]=stamp;dist0[p]=g;pre[p]=prev;
            q.push({p,g,g+h*13/10});
        };
        if(a.thru)for(int l:{0,2})goal[a.p%N+l*N]=stamp;
        else goal[a.p]=stamp;
        for(int p:n.tree)push(p,-1,0);
#ifdef GRID2_BAND
        int remainingPops=band::enabled()?band::threshold():-1;
#endif
        while(!q.empty()){
#ifdef GRID2_BAND
            if(remainingPops>0 && --remainingPops==0){
                end=band::attempt(n,a,vias,dd,q.top().f);
                if(end>=0)break;
            }
#endif
            Step tip=q.top();q.pop();
            int p=tip.p,g=tip.g;
            if(g!=dist0[p])continue;
            if(goal[p]==stamp){end=p;break;}
#ifdef GRID2_FAST
            ++fastpath::stats.expanded;
            if(reduce)mark[p]=-stamp;
#endif
            int last=pre[p]<0?0:p-pre[p];
            const int bend=room::leaves(pre[p],p,n.id)?0:24;
            for(int j=0;j<8;j++){
                int u=p+dirs[j];
                if(!ok(grid[u],n.id)||!passable(p,j,n.id))continue;
                int w=(j%2?14:10)+(last&&last!=dirs[j]?bend:0)+cost(grid[u],penalty)+soft(u,n.id);
                push(u,p,g+w);
            }
            int vp=p%N+3*N, other=p%N+(2-p/N)*N;
            auto nearVia=[&](int v){
                return v/N==3 && abs(X(v)-X(p))*pitch<2*viaRadius-eps
                              && abs(Y(v)-Y(p))*pitch<2*viaRadius-eps;
            };
            if(ok(grid[vp],n.id)&&ok(grid[other],n.id)
               &&none_of(vias.begin(),vias.end(),nearVia))
                push(other,p,g+cost(grid[vp],penalty*6)+470+soft(vp,n.id));
        }
#ifdef GRID2_FAST
        };
        priority_queue<Step> ordinary;
        if(mode=="heap"||mode=="all"){
            static fastpath::Heap heap;
            heap.a.clear();
            search(heap,limited,prune);
        }else search(ordinary,limited,prune);
        if(end<0&&(limited||prune)){
            ++fastpath::stats.retries;
            priority_queue<Step> complete;
            search(complete,false,false);
        }
#endif
        if(end<0){conflict("unreachable",n.name,a.p,1,a.ref);cerr<<"unreachable "<<n.name<<" "<<a.ref<<"\n";return false;}
        vector<int> path;
        for(int p=end;p!=-1;p=pre[p]){
            path.push_back(p);
            if(pre[p]!=-1&&p/N!=pre[p]/N)path.push_back(p%N+3*N);
        }
        for(int p:path){
            n.painted.push_back(p);
            if(p/N==3)vias.push_back(p);
            if(p/N==3)for(int l:{0,2})n.tree.push_back(p%N+l*N);
            else n.tree.push_back(p);
        }
        if(path.size()>1)n.paths.push_back(path);
        add(a);
    }
    return true;
}
void output(string file){
    ofstream out(file);
    out.exceptions(ios::badbit|ios::failbit);
    for(auto &n:nets)for(auto &v:n.paths){
        out<<n.name<<" "<<widthUm;
        for(int i=0;i<int(v.size());i++){
            int p=v[i];
            if(i&&i+1<int(v.size())&&p/N!=3&&2*p==v[i-1]+v[i+1]&&p/N==v[i-1]/N)continue;
            out<<" "<<X(p)+originX<<" "<<Y(p)+originY<<" "<<p/N;
        }
        out<<"\n";
    }
    out.close();
}
#ifdef GRID2_RELIEF
#include "grid2_local.h"
#endif
#include "grid2_anchor.h"
#include "grid2_branch.h"
#include "grid2_smooth.h"
#ifdef GRID2_RELIEF
#include "grid2_spokes.h"
#endif
#include "live.h"
#include "checkpoint.h"
int run(int argc,char**argv){
    if(argc<9 || argc>11 || !(cin>>leftEdge>>rightEdge>>topEdge>>bottomEdge))return 3;
    bool smooth=false,partial=false;
    for(int j=9;j<argc;j++){
        string flag=argv[j];
        if(flag=="--smooth"&&!smooth)smooth=true;
        else if(flag=="--branch"&&!partial)partial=true;
        else return 3;
    }
    if(partial&&(getenv("PCB_LOAD")||getenv("PCB_SAVE")))return 3;
    widthUm=stoi(argv[3]);radius=widthUm/2000.;
    gap=stod(argv[4]);viaRadius=stod(argv[5])/2;drillRadius=stod(argv[6])/2;
    edge=stod(argv[7]);passLimit=stoi(argv[8]);
    if(!(radius>0&&radius<=1&&gap>0&&gap<=1&&viaRadius>drillRadius
         &&drillRadius>0&&viaRadius<=1&&edge>=.05&&edge<=2&&passLimit>0))return 3;
    int halo = 2 + int(ceil((2*max(radius,viaRadius)+max(gap,.125))/pitch));
    trialMode=string(argv[1])=="--trial";
    diagnostics=trialMode||getenv("PCB_ASSIST_DIAG");
    field::setup(leftEdge,rightEdge,topEdge,bottomEdge,halo,4*(sizeof(Cell)+(getenv("PCB_SPOKES")?5:4)*sizeof(int)));
    grid.resize(M);
    dist0.resize(M); pre.resize(M); goal.resize(M); mark.resize(M);
    bool retry=false, planar=false;
    int side=-1; // The only layer for tracks.
    string cmd;
    RouteArea region;
    while(cin>>cmd){
#if defined(GRID2_RECOVERY) && defined(GRID2_RELIEF)
        if(cmd=="padpoly"||cmd=="maskpoly"){if(!copper::readPad(cin,cmd=="maskpoly"))return 3;continue;}
#endif
        if(cmd=="hole"){
            if(!readDrill(cin,max(viaRadius,radius),[](int p,int net,double d,double g,double sep){
                if(d<sep+drillRadius-eps)grid[p+3*N].stop=-1;
                if(d<g+viaRadius-eps)forbid(grid[p+3*N],net);
                if(d<std::hypot(g+radius,pitch/std::sqrt(2.))-eps)
                    for(int z:{0,2})forbid(grid[p+z*N],net);
            },[](int net,double x,double y,double u,double v,double r,double g){
                room::keep(net,3,{x,y,u,v,r+g-gap},false);
            }))return 3;
            continue;
        }
        if(cmd=="priority"){
            int rank;
            if(nets.empty() || !(cin>>rank) || (rank!=-1 && rank!=1))return 3;
            nets.back().priority=rank;
            continue;
        }
        if(cmd=="wide"){
            int um;
            if(nets.empty() || !(cin>>um) || um<1 || um>100000)return 3;
            room::wanted[nets.back().id]=um;
            continue;
        }
        if(cmd=="group"||cmd=="apart"||cmd=="pool"){if(!barrier::read(cin,cmd))return 3;continue;}
        if(cmd=="alt"||cmd=="crossed"){if(!anchor::read(cin,cmd))return 3;continue;}
        if(cmd=="area"){if(!region.read(cin))return 3;continue;}
        if(cmd=="novia"){ // A rectangle that no via may reach into. Tracks may.
            double x,y,u,v;
            if(!(cin>>x>>y>>u>>v)||!field::localize(x,y,u,v)||x>=u||y>=v)return 3;
            const double reach=viaRadius/pitch;
            for(int j=max(0,int(ceil(y-reach)));j<=min(H-1,int(floor(v+reach)));j++)
            for(int i=max(0,int(ceil(x-reach)));i<=min(W-1,int(floor(u+reach)));i++)
                if(hypot(max({x-i,i-u,0.}),max({y-j,j-v,0.}))*pitch<viaRadius-eps)grid[at(i,j,3)].stop=-1;
            continue;
        }
        if(cmd=="side"){if(side>=0||!(cin>>side)||(side!=0&&side!=2))return 3;continue;}
        if(cmd=="ring"){if(!contour::read(cin))return 3;}
        else if(cmd=="planar"){ planar=true; }
        else if(cmd=="contact_retry"){ retry=true; }
        else if(cmd=="window"){
            int l,vertical,count;
            double x,y,u,v;
            if(!(cin>>l>>x>>y>>u>>v>>vertical>>count) || (l!=0&&l!=2)
                || !field::localize(x,y,u,v) || x>=u || y>=v || count<1 || count>max(W,H))return 3;
            map<int,int> lanes;
            for(int n=0;n<count;n++){
                int axis,id;
                if(!(cin>>axis>>id)||!id)return 3;
                lanes[axis-(vertical?originX:originY)]=id;
            }
            // Half a diagonal tick covers edges between tested samples.
            double track=(radius+.04)/pitch,via=(viaRadius+.06)/pitch;
            double span=max(track,via);
            for(int j=max(0,int(y-span));j<=min(H-1,int(v+span));j++)
            for(int i=max(0,int(x-span));i<=min(W-1,int(u+span));i++){
                double distance=max({x-i,i-u,y-j,j-v});
                if(distance<=via)grid[at(i,j,3)].stop=-1;
                if(distance<=track){
                    auto it=lanes.find(vertical?i:j);
                    forbid(grid[at(i,j,l)],it==lanes.end()?-1:it->second);
                }
            }
        }
        else if(cmd=="s"){
            int id,k,l,rect,special;double x,y,u,v,r;
            if(!(cin>>id>>k>>l>>x>>y>>u>>v>>r>>rect>>special)
               ||(l!=0&&l!=2&&l!=3)||!(r>=0&&(r<=5||(id==-1&&l==3&&!rect&&x==u&&y==v&&r<=100)))
               ||!field::localize(x,y,u,v)||(rect&&(x>u||y>v)))return 3;
            shape(id,l,x,y,u,v,r,rect,special==2);
        }else if(cmd=="n"){
            Net n;int kind;
            if(!(cin>>n.id>>kind>>n.name)||n.id<=0)return 3;
            nets.push_back(n);
        }else if(cmd=="p"){
            int i,j,l;string ref;
            if(!(cin>>i>>j>>l>>ref)||nets.empty()||!field::anchor(i,j)
               ||(l!=0&&l!=2&&l!=3))return 3;
            nets.back().pads.push_back({at(i,j,l%3),l==3,ref});
        }else return 3;
    }
    for(auto &n:nets)if(n.pads.empty())return 3;
    if(planar||side>=0)for(int p=3*N;p<4*N;++p)grid[p].stop=-1;
    if(side>=0){
        // A hole is reached from this side only, so its pad becomes one of this layer.
        for(int p=(2-side)*N;p<(3-side)*N;++p)grid[p].stop=-1;
        for(auto& n:nets)for(auto& a:n.pads)if(a.thru){a.p=a.p%N+side*N;a.thru=false;}
    }
    init();
    contour::apply({edge+radius},edge+viaRadius,[](int,int p,bool via){
        if(via)grid[p+3*N].stop=-1;
        else for(int l:{0,2})grid[p+l*N].stop=-1;
    });
    region.mask({radius},viaRadius,[](int,int p,bool via){
        if(via)grid[p+3*N].stop=-1;
        else for(int l:{0,2})grid[p+l*N].stop=-1;
    });
#ifdef GRID2_ESCAPE
    if(!escape_pad::choose(getenv("PCB_ESCAPES")))return 3;
#endif
    anchor::choose(!trialMode&&string(argv[1])!="--escape"); // Both ask whether every pad has a way out.
    // Probe each net in isolation. No paint, congestion or output files.
    if(string(argv[1])=="--escape"){
        for(auto &n:nets){
            bool blocked=false;
            for(auto &a:n.pads)
#ifdef GRID2_R4
            if(!openPad(a,n.id)){
#else
            if(!ok(grid[a.p],n.id)){
#endif
                cout<<n.name<<" "<<a.ref<<" blocked\n";
                blocked=true;
            }
            if(!blocked&&!route(n)){
                cout<<n.name;
                for(auto &a:n.pads)cout<<" "<<a.ref;
                cout<<"\n";
            }
        }
        return 0;
    }
    for(auto &n:nets)for(auto &a:n.pads)
#ifdef GRID2_R4
        if(!openPad(a,n.id)){
#else
        if(grid[a.p].stop==-1){
#endif
            conflict("blocked",n.name,a.p,1,a.ref);
            cerr<<"Blocked pad anchor "<<a.ref<<" on "<<n.name<<"\n";
            return 2;
        }
#ifdef GRID2_RELIEF
    const char* repair=getenv("PCB_REPAIR_PATHS");
    const char* thermal=getenv("PCB_THERMAL");
    if((thermal||repair)&&!relief::load(thermal,repair!=nullptr))return 3;
    if(repair){
        const char* selected=getenv("PCB_REPAIR_NET");
        return selected?repairLocal(repair,argv[1],selected):3;
    }
    const char* sidecar=getenv("PCB_SPOKES");
    if(sidecar&&!trialMode&&!spokes::load(sidecar))return 3;
    // The widening leaves the spokes alone, so they limit it like pads do.
    for(auto& s:spokes::spots)for(auto& r:s.rays){
        const auto& a=spokes::pours[s.pour];
        room::keep(a.id,a.l,{r.x,r.y,r.u,r.v,(r.half+a.clear)*pitch-gap},false);
    }
#endif
    room::setup();
    barrier::setup(nets,room::wanted);
    barrier::hurry();
#ifdef GRID2_R4
    for(const auto& n:nets)if(!reachable(n)){
        cerr<<"@unreachable "<<n.name<<"\n";
        return 2;
    }
#endif
    mt19937 rng(stoul(argv[2]));
    LiveFrame live(trialMode);
    auto save=[&](int pass){
        room::refine();
#ifdef GRID2_RELIEF
        spokes::refine(rng,[&](int damaged){live.refining(pass,damaged);});
#endif
        if(smooth){
            string raw=string(argv[1])+".raw";
            output(raw+".tmp");
            if(rename((raw+".tmp").c_str(),raw.c_str()))throw runtime_error("raw output");
#ifdef GRID2_RELIEF
            spokes::polish();
#else
            polish::finish();
#endif
        }
        room::report();
        output(argv[1]);
    };
#ifdef GRID2_RELIEF
    if(const char* solved=trialMode?nullptr:getenv("PCB_SPOKES_FROM")){
        if(!spokes::resume(solved))return 3;
        if(getenv("PCB_SPOKES_CHECK"))spokes::report();
        else save(0);
        return 0;
    }
#endif
    int best=INT_MAX,stalled=0,remaining=INT_MAX;
    // A solved board that still breaks gaps between groups gets some more passes for them. The best one counts.
    vector<Net> solved;
    int closest=INT_MAX,idle=0,extra=0;
    auto finish=[&](int pass){
        if(!solved.empty()){
            for(auto& n:nets)paint(n,-1);
            nets=move(solved);
            for(auto& n:nets)paint(n,1);
            cerr<<"@barrier "<<closest<<"\n";
        }
        if(!trialMode)save(pass);
        return 0;
    };
    int first=checkpoint::restore(rng,{&grid},passLimit,best,stalled,remaining);
    for(int pass=first;pass<passLimit;pass++){
        penalty=min(500,10+pass*4);
        // In tight contact rows a pair can keep swapping a single crossing.
        // A short low-cost pass lets it displace a neighbouring clean route.
        if(retry && remaining<=6 && stalled>=12 && stalled%12==0)
            penalty=70;
        live.begin();
        room::ease(stalled,pass);
        shuffle(nets.begin(),nets.end(),rng);
        if(any_of(nets.begin(),nets.end(),[](const Net& n){return n.priority!=0;})){
            stable_sort(nets.begin(),nets.end(),[](const Net& a,const Net& b){return a.priority<b.priority;});
            if(const char* path=getenv("PCB_ASSIST_ORDER")){
                ofstream log(path,ios::app);
                log<<pass;
                for(const Net& n:nets)if(!pass||n.score)log<<" "<<n.priority<<":"<<n.name;
                log<<"\n";
            }
        }
        for(auto &n:nets){
            if(pass&&n.score==0)continue;
            if(!solved.empty()&&barrier::hurry())return finish(pass);
            paint(n,-1);
            if(partial && pass && pass%4 && branch::repair(n)){
                if(diagnostics)cerr<<"@branch "<<pass<<" "<<n.name<<"\n";
            }else if(!route(n))return 2;
            paint(n,1);live.progress(pass,n.name);
        }
        int total=0,count=0,near=0;
        barrier::still=true;  // its own copper is never too close to a net
        for(auto &n:nets){
            paint(n,-1);n.score=0;int hot=-1;
            for(int p:n.painted)if(grid[p].used){
                if(!n.score)hot=p;
                if(!n.score && pass+1==passLimit)conflict("congestion",n.name,p,1);
                live.hit(p);n.score++;grid[p].hist+=p/N==3?280:45;
                for(int off:dirs)if(unsigned(p+off)<M)grid[p+off].hist+=p/N==3?45:9;
            }
            if(diagnostics && hot>=0)
                cerr<<"@hot "<<pass<<" "<<n.name<<" "<<X(hot)+originX<<" "<<Y(hot)+originY<<" "<<hot/N<<" "<<n.score<<"\n";
            total+=n.score;count+=n.score>0;
            if(const int steps=barrier::broken(n.painted,n.id)){near+=steps;if(!n.score)n.score=1;}
            paint(n,1);
        }
        barrier::still=false;
        const bool clean=!total;
        remaining=count;
        if(total<best){best=total;stalled=0;}
        else ++stalled;
        if(barrier::on)cerr<<"@barrier_pass "<<pass<<" "<<near<<" "<<total<<"\n";
        if(!solved.empty())total=count=0; // whatever comes now, there is a board without conflicts
        cerr<<pass<<" "<<total<<" "<<count;
        if(count<=20)for(auto &n:nets)if(n.score)cerr<<" "<<n.name<<":"<<n.score;
        cerr<<"\n";
        live.publish(pass,total,"");
        if(total && pass+1<passLimit && checkpoint::pause(rng,{&grid},pass+1,best,stalled,remaining))return 75;
        if(!clean&&!solved.empty())++idle;
        if(clean&&(!near||!barrier::on))solved.clear();
        else if(clean&&near<closest){closest=near;solved=nets;idle=0;}
        else if(clean)++idle;
        if(clean&&!near||!solved.empty()&&(idle>=8||++extra>40||barrier::hurry()))return finish(pass);
    }
    if(!solved.empty())return finish(passLimit-1);
    return 1;
}

int main(int argc,char **argv){
    try { return run(argc,argv); }
    catch(const exception &error){
        cerr << "Grid: " << error.what() << "\n";
        return 3;
    }
}
