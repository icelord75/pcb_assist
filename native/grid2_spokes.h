#pragma once
// Keep the thermal spokes KiCad is going to draw. The map in grid2_thermal.h only makes them dearer to
// cross. Here a solved board is judged the way the filled pour will look: which spokes survive and
// whether the copper behind them still leads anywhere. Tracks in the way are then moved, and a pad that
// still lacks a spoke gets a short track into the pour. A trial stays only if it is legal and leaves
// less damage.
//   PCB_SPOKES         file of src/spoke_plan.py, without it nothing here runs
//   PCB_SPOKES_SECONDS time for the work, 300. The application limits only this stage
//   PCB_SPOKES_UNTIL   or seconds since the start of the router when it must end
//   PCB_SPOKES_EFFORT  search budget in millions of steps, 40
//   PCB_SPOKES_FROM    take up the finished paths of this file instead of routing
//   PCB_SPOKES_CHECK   with PCB_SPOKES_FROM, only print the verdict on every pad
// Sidecar coordinates in exported grid ticks, before the internal halo offset.
namespace spokes {
struct Point { double x,y; };
struct Ray { double x,y,u,v,half; };
struct Pour {
    int id,l,x0,y0,w,h,top=0;
    double clear,half;
    vector<char> mask;          // where the middle of the narrowest allowed copper fits on the bare board
    vector<unsigned short> cover; // how many cells of foreign tracks keep the pour away
    bool stale=true;
    vector<int> lab,size;       // connected copper with the current tracks, 0 is empty
    vector<vector<array<int,4>>> touch; // what else each small piece is joined to
    int cell(int x,int y)const{return x<x0||y<y0||x>=x0+w||y>=y0+h?-1:x-x0+w*(y-y0);}
    int label(int x,int y)const{int c=cell(x,y);return c<0?0:lab[c];}
};
struct Spot {                   // one pad in one pour
    int pour,need,least,tries=0; // spokes to keep, what KiCad asks for
    vector<Point> ring,rim;     // middle of the thermal gap, edge of the pad
    vector<Ray> rays,thin;      // spokes, and copper too narrow for a spoke that KiCad still counts
    vector<char> gone;          // which of the thin ones a track has cut
    vector<int> piece;          // copper behind every spoke, 0 for a lost one
    int home=0,joined=0,score=0;
    bool shown=false;
    static bool within(const vector<Point>& v,double x,double y){
        bool in=false;
        for(size_t i=0,j=v.size()-1;i<v.size();j=i++)
            if((v[i].y>y)!=(v[j].y>y)&&x<(v[j].x-v[i].x)*(y-v[i].y)/(v[j].y-v[i].y)+v[i].x)in=!in;
        return in;
    }
    bool inside(double x,double y)const{return within(ring,x,y);}
    bool onPad(int p)const{return within(rim,X(p),Y(p));}
};
inline vector<Pour> pours;
inline vector<Spot> spots;
inline map<int,vector<int>> laid; // sorted copper of every net, as the pours know it
inline vector<int> centre;      // net of the track or via in every cell
inline vector<int> worn;        // cells with a history cost of the current trial
inline vector<pair<int,int>> marks;
// Effort is counted in search steps and refilled cells, so that a repeated run gives the same board.
// The clock only keeps the whole run inside its time limit.
inline long long work=0,limit=0;
inline const chrono::steady_clock::time_point launched=chrono::steady_clock::now();
inline chrono::steady_clock::time_point deadline;
inline bool tired(){return work>limit||chrono::steady_clock::now()>deadline;}

inline double distance(double x,double y,const Ray& r){
    double dx=r.u-r.x,dy=r.v-r.y,len=dx*dx+dy*dy;
    double t=len?clamp(((x-r.x)*dx+(y-r.y)*dy)/len,0.,1.):0;
    return hypot(x-r.x-t*dx,y-r.y-t*dy);
}

bool load(const char* name){
    ifstream f(name);
    if(!f)return false;
    auto ring=[&](vector<Point>& v){
        int n;
        if(!(f>>n)||n<3||n>2000000)return false;
        v.resize(n);
        for(auto& p:v){
            if(!(f>>p.x>>p.y)||max(abs(p.x),abs(p.y))>1e7)return false;
            p.x-=originX;p.y-=originY;
        }
        return true;
    };
    vector<vector<Point>> rings;
    auto close=[&](){
        if(rings.empty())return;
        Pour& a=pours.back();
        double l=1e9,t=1e9,r=-1e9,b=-1e9;
        for(auto& v:rings)for(auto& p:v)l=min(l,p.x),r=max(r,p.x),t=min(t,p.y),b=max(b,p.y);
        a.x0=max(0,int(ceil(l)));a.y0=max(0,int(ceil(t)));
        a.w=max(0,min(W-1,int(floor(r)))-a.x0+1);a.h=max(0,min(H-1,int(floor(b)))-a.y0+1);
        a.mask.assign(size_t(a.w)*a.h,0);
        vector<vector<double>> cuts(a.h);
        for(auto& v:rings)for(size_t i=0,j=v.size()-1;i<v.size();j=i++){
            Point p=v[i],q=v[j];
            if(p.y>q.y)swap(p,q);
            for(int y=max(a.y0,int(ceil(p.y)));y<a.y0+a.h&&y<q.y;y++)
                cuts[y-a.y0].push_back(p.x+(q.x-p.x)*(y-p.y)/(q.y-p.y));
        }
        for(int j=0;j<a.h;j++){
            sort(cuts[j].begin(),cuts[j].end());
            for(size_t k=0;k+1<cuts[j].size();k+=2)
                for(int x=max(a.x0,int(ceil(cuts[j][k])));x<a.x0+a.w&&x<=cuts[j][k+1];x++)a.mask[x-a.x0+a.w*j]=1;
        }
        rings.clear();
    };
    string kind;
    while(f>>kind){
        if(kind=="pour"){
            close();
            Pour a{};
            if(!(f>>a.id>>a.l>>a.clear>>a.half)||a.id<=0||(a.l!=0&&a.l!=2)||!(a.clear>=0&&a.clear<=200)||!(a.half>=0&&a.half<=200))return false;
            pours.push_back(a);
        }else if(pours.empty())return false;
        else if(kind=="area"){
            rings.emplace_back();
            if(!ring(rings.back()))return false;
        }else if(kind=="pad"){
            Spot s{};
            s.pour=int(pours.size())-1;
            if(!(f>>s.need>>s.least)||s.need<0||s.need>s.least||s.least>8||!ring(s.ring)||!ring(s.rim))return false;
            spots.push_back(s);
        }else if(kind=="ray"||kind=="thin"){
            Ray r;
            if(!(f>>r.x>>r.y>>r.u>>r.v>>r.half)||spots.empty()||!(r.half>0&&r.half<=200)
               ||max({abs(r.x),abs(r.y),abs(r.u),abs(r.v)})>1e7)return false;
            r.x-=originX;r.u-=originX;r.y-=originY;r.v-=originY;
            (kind=="ray"?spots.back().rays:spots.back().thin).push_back(r);
        }else return false;
    }
    close();
    for(auto& a:pours)a.cover.assign(a.mask.size(),0);
    centre.assign(M,0);
    return f.eof();
}

template<class F> void around(const Ray& r,double reach,F&& f){
    for(int y=max(0,int(ceil(min(r.y,r.v)-reach)));y<=min(H-1,int(floor(max(r.y,r.v)+reach)));y++)
        for(int x=max(0,int(ceil(min(r.x,r.u)-reach)));x<=min(W-1,int(floor(max(r.x,r.u)+reach)));x++){
            double d=distance(x,y,r);
            if(d<reach)f(x,y,d);
        }
}

// Tell the pours what has changed since the last time. Most trials move a few short stretches.
void refresh(){
    for(auto& n:nets){
        vector<int> now=n.painted,gone,fresh;
        sort(now.begin(),now.end());
        now.erase(unique(now.begin(),now.end()),now.end());
        auto& old=laid[n.id];
        set_difference(old.begin(),old.end(),now.begin(),now.end(),back_inserter(gone));
        set_difference(now.begin(),now.end(),old.begin(),old.end(),back_inserter(fresh));
        if(gone.empty()&&fresh.empty())continue;
        for(auto& a:pours){
            if(n.id==a.id){a.stale=true;continue;}
            for(int z:{a.l,3}){
                const double reach=a.clear+a.half+(z==3?viaRadius:radius)/pitch-.25;
                const int span=int(reach);
                vector<int> wide(2*span+1);
                for(int j=-span;j<=span;j++)wide[j+span]=int(sqrt(reach*reach-j*j));
                for(auto [cells,add]:{pair{&gone,-1},pair{&fresh,1}})for(int p:*cells)if(p/N==z){
                    int x=X(p)-a.x0,y=Y(p)-a.y0;
                    if(x<-span||y<-span||x>=a.w+span||y>=a.h+span)continue;
                    a.stale=true;
                    for(int j=max(-span,-y);j<=min(span,a.h-1-y);j++){
                        auto row=a.cover.data()+size_t(a.w)*(y+j);
                        for(int i=max(0,x-wide[j+span]);i<=min(a.w-1,x+wide[j+span]);i++)row[i]+=add;
                    }
                }
            }
        }
        old=move(now);
    }
}

// The pour as KiCad will fill it: foreign copper with its clearance taken out, too narrow necks gone.
void fill(Pour& a){
    a.stale=false;
    work+=a.mask.size()/64;
    a.lab.resize(a.mask.size());
    for(size_t i=0;i<a.mask.size();i++)a.lab[i]=a.mask[i]&&!a.cover[i]?-1:0;
    a.size.assign(1,0);
    vector<int> todo;
    for(int c=0;c<int(a.lab.size());c++)if(a.lab[c]==-1){
        int name=int(a.size.size()),count=0;
        a.lab[c]=name;todo.push_back(c);
        while(!todo.empty()){
            int q=todo.back();todo.pop_back();++count;
            int x=q%a.w;
            auto step=[&](int t){if(a.lab[t]==-1){a.lab[t]=name;todo.push_back(t);}};
            if(x)step(q-1);
            if(x+1<a.w)step(q+1);
            if(q>=a.w)step(q-a.w);
            if(q+a.w<int(a.lab.size()))step(q+a.w);
        }
        a.size.push_back(count);
    }
    a.top=int(max_element(a.size.begin(),a.size.end())-a.size.begin());
    a.touch.assign(a.size.size(),{});
    // The copper of the piece reaches out by half its narrowest width, the track or via by its radius.
    auto join=[&](int x,int y,array<int,4> ends,double r){
        const double reach=a.half+r/pitch-.25;
        const int span=int(reach);
        for(int j=-span;j<=span;j++)for(int i=-span;i<=span;i++)if(i*i+j*j<=reach*reach){
            int c=a.label(x+i,y+j);
            if(c&&c!=a.top&&find(a.touch[c].begin(),a.touch[c].end(),ends)==a.touch[c].end())a.touch[c].push_back(ends);
        }
    };
    for(auto& n:nets)if(n.id==a.id){
        for(auto& p:n.pads)if(p.thru||p.p/N==a.l){int x=X(p.p),y=Y(p.p);join(x,y,{x,y,x,y},viaRadius);}
        for(auto& v:n.paths)for(size_t i=0;i<v.size();){
            // Whole straight runs, because a track that starts in the pad is no way out of its pocket.
            size_t j=i;
            while(j+1<v.size()&&v[j+1]/N==v[i]/N&&v[i]/N!=3&&(j==i||v[j+1]-v[j]==v[i+1]-v[i]))++j;
            if(v[i]/N==a.l||v[i]/N==3)
                for(size_t q=i;q<=j;q++)join(X(v[q]),Y(v[q]),{X(v[i]),Y(v[i]),X(v[j]),Y(v[j])},v[i]/N==3?viaRadius:radius);
            i=j>i&&j+1<v.size()&&v[j+1]/N==v[j]/N?j:j+1;
        }
    }
}

bool leads(const Pour& a,const Spot& s,int piece){
    if(!piece)return false;
    if(piece==a.top)return true;
    for(auto& t:a.touch[piece])if(!s.inside(t[0],t[1])&&!s.inside(t[2],t[3]))return true;
    return false;
}

// KiCad leaves out the spokes of a pocket that nothing but this pad touches.
bool alone(const Pour& a,const Spot& s,int piece){
    return piece!=a.top&&all_of(a.touch[piece].begin(),a.touch[piece].end(),[&](const array<int,4>& t){
        return t[0]==t[2]&&t[1]==t[3]&&s.inside(t[0],t[1]);});
}

// Straight pieces of a net, exactly as output() writes them.
template<class F> void segments(const Net& n,F&& f){
    for(auto& v:n.paths)for(size_t i=0,j;i+1<v.size();i=j){
        j=i+1;
        while(j+1<v.size()&&v[j+1]-v[j]==v[i+1]-v[i])++j;
        if(v[i]/N==v[j]/N&&v[i]/N!=3)f(v[i],v[j]);
    }
}

// Whether the finished fill holds this point.
bool covered(const Pour& a,int x,int y){
    const int r=int(a.half);
    for(int j=-r;j<=r;j++)for(int i=-r;i<=r;i++)if(i*i+j*j<=a.half*a.half&&a.label(x+i,y+j))return true;
    return false;
}

// The same under the pad: a spoke starts at its centre.
bool spoked(const Spot& s,int p){
    double cx=0,cy=0;
    for(auto& q:s.ring){cx+=q.x/s.ring.size();cy+=q.y/s.ring.size();}
    for(size_t i=0;i<s.rays.size();i++)if(s.piece[i]){
        const Ray& r=s.rays[i];
        double dx=r.u-r.x,dy=r.v-r.y,len=hypot(dx,dy),x=X(p)-cx,y=Y(p)-cy;
        if(len&&(x*dx+y*dy)/len>=.5&&abs(x*dy-y*dx)/len<=r.half)return true;
    }
    return false;
}

// Points where tracks of the pad's own net cross the thermal gap.
vector<Point> exits(const Pour& a,const Spot& s){
    double l=1e9,t=1e9,r=-1e9,b=-1e9;
    for(auto& p:s.ring)l=min(l,p.x),r=max(r,p.x),t=min(t,p.y),b=max(b,p.y);
    vector<Point> out;
    for(auto& n:nets)if(n.id==a.id)for(auto& v:n.paths)for(size_t i=1;i<v.size();i++){
        int p=v[i-1],q=v[i];
        if(p/N!=a.l||q/N!=a.l||X(p)<l-1||X(p)>r+1||Y(p)<t-1||Y(p)>b+1)continue;
        if(s.inside(X(p),Y(p))!=s.inside(X(q),Y(q))){
            Point e{(X(p)+X(q))/2.,(Y(p)+Y(q))/2.};
            if(none_of(out.begin(),out.end(),[&](Point o){return hypot(o.x-e.x,o.y-e.y)<2*radius/pitch+1;}))out.push_back(e);
        }
    }
    return out;
}

// Total damage. An error KiCad reports outweighs any number of silent losses at the same pad.
int judge(){
    for(auto& n:nets)for(int p:n.painted)centre[p]=n.id;
    refresh();
    for(auto& a:pours)if(a.stale)fill(a);
    for(auto& s:spots){
        Pour& a=pours[s.pour];
        auto broken=[&](const Ray& r){
            bool cut=false;
            for(int z:{a.l,3})around(r,.8*r.half+a.clear+(z==3?viaRadius:radius)/pitch-.25,[&](int x,int y,double){
                int id=centre[at(x,y,z)];
                cut|=id&&id!=a.id;
            });
            return cut;
        };
        s.gone.clear();
        for(auto& r:s.thin){
            // Copper behind the gap can be cut as well.
            bool bare=false,held=false;
            for(int j:{0,-1,1})for(int k:{0,-1,1}){
                int c=a.cell(int(lround(r.u))+k,int(lround(r.v))+j);
                bare|=c>=0&&a.mask[c];held|=c>=0&&a.lab[c];
            }
            s.gone.push_back(broken(r)||(bare&&!held));
        }
        s.piece.assign(s.rays.size(),0);
        for(size_t i=0;i<s.rays.size();i++){
            const Ray& r=s.rays[i];
            if(!broken(r))for(int j:{0,-1,1})for(int k:{0,-1,1})if(!s.piece[i])s.piece[i]=a.label(int(lround(r.u))+k,int(lround(r.v))+j);
        }
    }
    int total=0;
    for(auto& s:spots){
        Pour& a=pours[s.pour];
        // Another pad behind the same small piece is a way out too.
        map<int,int> behind;
        for(int c:s.piece)if(c)++behind[c];
        auto lively=[&](int c){
            if(leads(a,s,c))return true;
            for(auto& o:spots)if(&o!=&s&&o.pour==s.pour&&find(o.piece.begin(),o.piece.end(),c)!=o.piece.end())return true;
            return false;
        };
        auto own=exits(a,s);
        const int thin=int(count(s.gone.begin(),s.gone.end(),0));
        int good=0,free=0,all=thin,seen=thin,led=0;
        s.home=0;
        for(auto [c,n]:behind){
            all+=n;
            const bool live=lively(c);
            if(live||!alone(a,s,c))seen+=n;
            if(!live)continue;
            good+=n;
            if(!s.home||make_pair(n,a.size[c])>make_pair(behind[s.home],a.size[s.home]))s.home=c;
        }
        for(auto& e:own){
            bool over=false;
            for(size_t i=0;i<s.rays.size();i++)
                over|=s.piece[i]&&distance(e.x,e.y,s.rays[i])<s.rays[i].half+radius/pitch;
            free+=!over;
        }
        s.joined=good+free;
        // KiCad says nothing about a pad without spokes. Otherwise it adds up the spokes and the tracks, on
        // any layer, with one end on the pad and the other one in this fill. A short track that lies on a
        // spoke passes there too, though it adds no copper. It never counts in `joined`.
        for(auto& n:nets)if(n.id==a.id&&all)segments(n,[&](int p,int q){
            auto held=[&](int e){return s.inside(X(e),Y(e))?spoked(s,e):covered(a,X(e),Y(e));};
            led+=(s.onPad(p)&&held(q))||(s.onPad(q)&&held(p));
        });
        s.shown=all&&seen+led<s.least;
        s.score=100*s.shown+10*max(0,s.least-s.joined)+(good||s.rays.empty()?0:5);
        total+=s.score;
    }
    for(auto& n:nets)for(int p:n.painted)centre[p]=0;
    return total;
}

void hold(int p,int id){
    marks.push_back({p,grid[p].thermal});
    grid[p].thermal=-1000-id;
}

// Reserve the way from the pad to the main copper for the easiest lost spokes. Returns the nets on it.
set<int> reserve(Spot& s,int variant){
    Pour& a=pours[s.pour];
    struct Way { int cost; vector<int> cells; size_t ray; bool pocket; };
    vector<Way> ways;
    int good=0,home=s.home?s.home:a.top;
    for(size_t i=0;i<s.rays.size();i++){
        if(s.piece[i]==home){++good;continue;}
        const Ray& r=s.rays[i];
        // Cheapest way through the bare pour. A cell taken by a foreign track costs as much as a long detour.
        constexpr int reach=240;
        int sx=int(lround(r.u)),sy=int(lround(r.v)),start=-1;
        for(int j:{0,-1,1})for(int k:{0,-1,1}){
            int c=a.cell(sx+k,sy+j);
            if(start<0&&c>=0&&a.mask[c])start=c;
        }
        if(start<0)continue;
        unordered_map<int,pair<int,int>> best;
        priority_queue<pair<int,int>,vector<pair<int,int>>,greater<>> open;
        best[start]={0,-1};open.push({0,start});
        int end=-1;
        while(!open.empty()){
            auto [d,c]=open.top();open.pop();
            if(d>best[c].first)continue;
            if(a.lab[c]==home){end=c;break;}
            int x=c%a.w,y=c/a.w;
            for(int k=0;k<4;k++){
                int u=x+(k==0)-(k==1),v=y+(k==2)-(k==3);
                if(u<0||v<0||u>=a.w||v>=a.h||abs(u+a.x0-sx)>reach||abs(v+a.y0-sy)>reach)continue;
                int q=u+a.w*v,cost=d+(a.lab[q]?1:variant%2?4:20);
                if(!a.mask[q])continue;
                auto it=best.find(q);
                if(it!=best.end()&&it->second.first<=cost)continue;
                best[q]={cost,c};open.push({cost,q});
            }
        }
        if(end<0)continue;
        Way w{best[end].first+(s.piece[i]?0:20),{},i,s.piece[i]!=0};
        for(int c=end;c>=0;c=best[c].second)w.cells.push_back(c);
        ways.push_back(move(w));
    }
    // A spoke into a cut off piece is an error of its own, so it comes first.
    sort(ways.begin(),ways.end(),[](const Way& p,const Way& q){return make_pair(!p.pocket,p.cost)<make_pair(!q.pocket,q.cost);});
    if(variant==2&&ways.size()>1&&!ways[0].pocket)rotate(ways.begin(),ways.begin()+1,ways.end());
    set<int> blockers;
    auto take=[&](const Ray& q,double half){
        for(int z:{a.l,3})around(q,half+a.clear+(z==3?viaRadius:radius)/pitch,[&](int x,int y,double){
            int p=at(x,y,z);
            if(centre[p]&&centre[p]!=a.id)blockers.insert(centre[p]);
            if(grid[p].thermal!=-1000-a.id)hold(p,a.id);
        });
    };
    // The error may be only about narrow copper. Free it as well.
    if(s.shown)for(size_t i=0;i<s.thin.size();i++)if(s.gone[i])take(s.thin[i],s.thin[i].half);
    for(auto& w:ways){
        if(!w.pocket&&good>=s.need&&variant<3)break;
        ++good;
        const Ray& r=s.rays[w.ray];
        take(r,r.half);
        for(int c:w.cells){
            double x=c%a.w+a.x0,y=c/a.w+a.y0;
            take({x,y,x,y,0},a.half);
        }
    }
    return blockers;
}

// Lead one net around the reserved and the occupied cells, a stretch of its track at a time. All other
// copper of the net stays. False if that is not possible, then the net is routed again as a whole.
bool detour(Net& n,int reach){
    auto hot=[&](int p){return grid[p].used||relief::extra(p,n.id)>=400;};
    for(int round=0;round<12;round++){
        unordered_map<int,int> refs;
        for(int p:n.painted)++refs[p];
        unordered_set<int> fixed;
        for(auto& a:n.pads)fixed.insert(a.p%N);
        for(auto& v:n.paths){fixed.insert(v.front()%N);fixed.insert(v.back()%N);}
        vector<int>* path=nullptr;
        int at0=0;
        for(auto& v:n.paths){
            for(int i=0;i<int(v.size())&&!path;i++)if(hot(v[i])){path=&v;at0=i;}
            if(path)break;
        }
        if(!path)return true;
        auto& v=*path;
        auto loose=[&](int i){return i>0&&i+1<int(v.size())&&!fixed.count(v[i]%N)&&refs[v[i]]==1;};
        if(!loose(at0))return false;
        int a=at0,b=at0;
        auto solid=[&](int i){return v[i]/N!=3&&!hot(v[i]);};
        while(loose(a)&&(at0-a<reach||!solid(a)))--a;
        while(loose(b)&&(b-at0<reach||!solid(b)))++b;
        if(!solid(a)||!solid(b))return false;
        unordered_set<int> removed(v.begin()+a+1,v.begin()+b);
        vector<int> vias;
        for(int p:n.painted)if(p/N==3&&!removed.count(p))vias.push_back(p);
        const int start=v[a],finish=v[b],margin=reach+40;
        const int l=min(X(start),X(finish))-margin,r=max(X(start),X(finish))+margin;
        const int t=min(Y(start),Y(finish))-margin,d=max(Y(start),Y(finish))+margin;
        ++stamp;
        priority_queue<Step> open;
        auto push=[&](int p,int prev,int g){
            if(X(p)<l||X(p)>r||Y(p)<t||Y(p)>d||(mark[p]==stamp&&g>=dist0[p]))return;
            // Joining another branch of the same net would close a loop.
            if(p!=finish&&prev>=0&&refs.count(p)&&!removed.count(p))return;
            mark[p]=stamp;dist0[p]=g;pre[p]=prev;
            open.push({p,g,g+(oct(p,finish)+(p/N==finish/N?0:180))*13/10});
        };
        push(start,-1,0);
        bool found=false;
        while(!open.empty()){
            Step tip=open.top();open.pop();
            int p=tip.p;
            if(tip.g!=dist0[p])continue;
            ++work;
            if(p==finish){found=true;break;}
            int last=pre[p]<0?0:p-pre[p];
            for(int j=0;j<8;j++){
                int u=p+dirs[j];
                if(!ok(grid[u],n.id)||!passable(p,j,n.id))continue;
                push(u,p,tip.g+(j%2?14:10)+(last&&last!=dirs[j]?24:0)+cost(grid[u],penalty)+soft(u,n.id));
            }
            int vp=p%N+3*N,other=p%N+(2-p/N)*N;
            if(ok(grid[vp],n.id)&&ok(grid[other],n.id)&&none_of(vias.begin(),vias.end(),[&](int q){
                    return abs(X(q)-X(p))*pitch<2*viaRadius-eps&&abs(Y(q)-Y(p))*pitch<2*viaRadius-eps;}))
                push(other,p,tip.g+cost(grid[vp],penalty*6)+470+soft(vp,n.id));
        }
        if(!found)return false;
        vector<int> middle;
        for(int p=finish;p!=start;p=pre[p]){
            if(p!=finish)middle.push_back(p);
            if(p/N!=pre[p]/N)middle.push_back(p%N+3*N);
        }
        reverse(middle.begin(),middle.end());
        // Still hot: the cheapest way crosses on purpose. Leave it to the next pass.
        bool open_end=any_of(middle.begin(),middle.end(),hot);
        n.painted.erase(remove_if(n.painted.begin(),n.painted.end(),[&](int p){return removed.count(p);}),n.painted.end());
        n.painted.insert(n.painted.end(),middle.begin(),middle.end());
        v.erase(v.begin()+a+1,v.begin()+b);
        v.insert(v.begin()+a+1,middle.begin(),middle.end());
        if(open_end)return true;
    }
    return true;
}

// Negotiate the marked nets again. Others join when they are in the way.
bool settle(mt19937& rng,map<int,Net>& before,size_t most,int reach){
    size_t least=SIZE_MAX;
    for(int pass=0,idle=0;pass<24&&idle<8;pass++){
        penalty=30+20*pass;
        vector<Net*> order;
        for(auto& n:nets)if(n.score)order.push_back(&n);
        if(order.empty())return true;
        if(order.size()<least){least=order.size();idle=0;}
        else ++idle;
        shuffle(order.begin(),order.end(),rng);
        // Copper that has moved can only disturb the nets next to it.
        vector<array<int,4>> moved;
        for(auto n:order){
            vector<int> old=n->painted;
            if(!before.count(n->id)){
                if(before.size()>=most)return false;
                before.emplace(n->id,*n);
            }
            paint(*n,-1);
            bool found=reach&&pass<16&&detour(*n,reach);
            if(!found){
#ifdef GRID2_FAST
                const long long steps=fastpath::stats.expanded;
                found=route(*n);
                work+=fastpath::stats.expanded-steps;
#else
                found=route(*n);
                work+=N/4;
#endif
            }
            paint(*n,1);
            if(!found||tired())return false;
            unordered_set<int> kept(old.begin(),old.end());
            const int halo=2+int(ceil((2*max(radius,viaRadius)+max(gap,.125))/pitch));
            array<int,4> box{INT_MAX,INT_MAX,INT_MIN,INT_MIN};
            for(int p:n->painted)if(!kept.count(p))
                box={min(box[0],X(p)-halo),min(box[1],Y(p)-halo),max(box[2],X(p)+halo),max(box[3],Y(p)+halo)};
            moved.push_back(box);
        }
        for(auto& n:nets){
            if(!n.score&&none_of(n.painted.begin(),n.painted.end(),[&](int p){
                    return any_of(moved.begin(),moved.end(),[&](const array<int,4>& b){return X(p)>=b[0]&&Y(p)>=b[1]&&X(p)<=b[2]&&Y(p)<=b[3];});}))continue;
            paint(n,-1);n.score=0;
            for(int p:n.painted)if(grid[p].used){
                ++n.score;
                grid[p].hist+=p/N==3?280:45;worn.push_back(p);
                for(int off:dirs)if(unsigned(p+off)<M){grid[p+off].hist+=p/N==3?45:9;worn.push_back(p+off);}
            }
            paint(n,1);
        }
    }
    return none_of(nets.begin(),nets.end(),[](const Net& n){return n.score;});
}

// A track from the pad into the main pour, where no spoke can be freed. Takes only empty space.
bool link(Spot& s,int& best){
    const Pour& a=pours[s.pour];
    auto net=find_if(nets.begin(),nets.end(),[&](const Net& n){return n.id==a.id;});
    if(net==nets.end())return false;
    Net& n=*net;
    int start=-1;
    for(auto& q:n.pads)if((q.thru||q.p/N==a.l)&&s.inside(X(q.p),Y(q.p)))start=q.p%N+a.l*N;
    if(start<0||!ok(grid[start],n.id))return false;
    const Net old=n;
    const auto own=exits(a,s);
    paint(n,-1);
    vector<int> vias;
    for(int p:n.painted)if(p/N==3)vias.push_back(p);
    constexpr int reach=160;
    auto fits=[&](int p){return ok(grid[p],n.id)&&!grid[p].used;};
    auto fresh=[&](int p,int q){
        // A second track on the same way out or on a living spoke adds no connection.
        if(p/N!=a.l||s.inside(X(p),Y(p))==s.inside(X(q),Y(q)))return true;
        const double x=(X(p)+X(q))/2.,y=(Y(p)+Y(q))/2.;
        for(auto& e:own)if(hypot(e.x-x,e.y-y)<2*radius/pitch+1)return false;
        for(size_t i=0;i<s.rays.size();i++)if(s.piece[i]&&leads(a,s,s.piece[i])&&distance(x,y,s.rays[i])<s.rays[i].half+radius/pitch)return false;
        return true;
    };
    auto arrived=[&](int p){
        if(s.inside(X(p),Y(p)))return false;
        for(auto& q:pours)if(q.id==a.id&&q.l==p/N){
            int c=q.label(X(p),Y(p));
            if(c&&(c==q.top||(&q==&a&&c==s.home)))return true;
        }
        return false;
    };
    ++stamp;
    priority_queue<Step> open;
    auto push=[&](int p,int prev,int g){
        if(abs(X(p)-X(start))>reach||abs(Y(p)-Y(start))>reach||(mark[p]==stamp&&g>=dist0[p]))return;
        mark[p]=stamp;dist0[p]=g;pre[p]=prev;open.push({p,g,g});
    };
    push(start,-1,0);
    int end=-1;
    while(!open.empty()){
        Step tip=open.top();open.pop();
        int p=tip.p;
        if(tip.g!=dist0[p])continue;
        ++work;
        if(arrived(p)){end=p;break;}
        int last=pre[p]<0?0:p-pre[p];
        for(int j=0;j<8;j++){
            int u=p+dirs[j];
            // KiCad only sees a straight track from the pad into the fill.
            const int bend=last&&last!=dirs[j]?(s.onPad(p)||p/N!=a.l?24:300):0;
            if(fits(u)&&passable(p,j,n.id)&&fresh(p,u))
                push(u,p,tip.g+(j%2?14:10)+bend+soft(u,n.id));
        }
        int vp=p%N+3*N,other=p%N+(2-p/N)*N;
        if(fits(vp)&&fits(other)&&none_of(vias.begin(),vias.end(),[&](int q){
                return abs(X(q)-X(p))*pitch<2*viaRadius-eps&&abs(Y(q)-Y(p))*pitch<2*viaRadius-eps;}))
            push(other,p,tip.g+470+soft(vp,n.id));
    }
    if(end>=0){
        vector<int> path;
        for(int p=end;p>=0;p=pre[p]){
            path.push_back(p);
            if(pre[p]>=0&&p/N!=pre[p]/N)path.push_back(p%N+3*N);
        }
        reverse(path.begin(),path.end());
        n.painted.insert(n.painted.end(),path.begin(),path.end());
        n.paths.push_back(move(path));
    }
    paint(n,1);
    if(end<0)return false;
    int now=judge();
    if(now<best){best=now;return true;}
    paint(n,-1);n=old;paint(n,1);
    judge();
    return false;
}

// show(pads) reports how many pads are damaged at the start and after every improvement.
template<class F> void refine(mt19937& rng,F&& show){
    if(spots.empty())return;
    auto start=chrono::steady_clock::now();
    const long long effort=1000000LL*(getenv("PCB_SPOKES_EFFORT")?atoi(getenv("PCB_SPOKES_EFFORT")):40);
    const char *until=getenv("PCB_SPOKES_UNTIL"),*seconds=getenv("PCB_SPOKES_SECONDS");
    const auto end=until?launched+chrono::seconds(atoi(until)):start+chrono::seconds(seconds?atoi(seconds):300);
    // Short tracks are cheap and come last. A slow computer would never get to them, so the last third is theirs.
    const auto share=until?chrono::seconds(0):(end-start)/3;
    deadline=end-share;
    for(auto& c:grid)c.hist=0;
    int best=judge(),first=best,trials=0,kept=0,weight=relief::weight;
    auto damaged=[]{return int(count_if(spots.begin(),spots.end(),[](const Spot& s){return s.score>0;}));};
    const int harmed=damaged();
    show(harmed);
    relief::weight=60;
    int links=0;
    auto tracks=[&]{
        for(bool more=true;more;){
            more=false;
            for(auto& s:spots)if(s.score&&chrono::steady_clock::now()<deadline&&link(s,best)){more=true;++links;show(damaged());}
        }
    };
    // First all damaged pads together, then one at a time.
    bool every=true;
    while(best&&work<effort&&chrono::steady_clock::now()<deadline){
        // No single trial may eat the whole budget.
        limit=min(effort,work+effort/(every?4:12));
        vector<Spot*> chosen;
        if(every)for(auto& s:spots){if(s.score)chosen.push_back(&s);}
        else{
            Spot* next=nullptr;
            for(auto& s:spots)if(s.score&&s.tries<4&&(!next||make_pair(s.tries,-s.score)<make_pair(next->tries,-next->score)))next=&s;
            if(!next)break;
            chosen.push_back(next);
        }
        for(auto& n:nets)for(int p:n.painted)centre[p]=n.id;
        set<int> blockers;
        for(auto s:chosen)blockers.merge(reserve(*s,every?0:s->tries));
        if(!every)++chosen[0]->tries;
        for(auto& n:nets)for(int p:n.painted)centre[p]=0;
        bool better=false;
        if(!blockers.empty()){
            ++trials;
            map<int,Net> before;
            for(auto& n:nets)n.score=blockers.count(n.id);
            int reach=every?80:array<int,4>{80,80,300,0}[chosen[0]->tries-1];
            better=settle(rng,before,every?nets.size():blockers.size()+8,reach);
            int now=better?judge():0;
            better=better&&now<best;
            if(better){best=now;++kept;show(damaged());}
            else{
                for(auto& n:nets)if(before.count(n.id))paint(n,-1);
                for(auto& n:nets){
                    auto it=before.find(n.id);
                    if(it!=before.end()){n=move(it->second);paint(n,1);}
                    n.score=0;
                }
                judge();
            }
            for(int p:worn)grid[p].hist=0;
            worn.clear();
        }
        while(!marks.empty()){grid[marks.back().first].thermal=marks.back().second;marks.pop_back();}
        if(better)for(auto& s:spots)s.tries=0;
        every=every&&better;
    }
    deadline=max(end,chrono::steady_clock::now()+share);
    tracks();
    relief::weight=weight;
    cerr<<"@spokes "<<first<<" "<<best<<" "<<trials<<" "<<kept<<" "<<links<<" "<<work<<" "
        <<chrono::duration<double>(chrono::steady_clock::now()-start).count()<<"\n";
    cerr<<"@spoke_pads "<<spots.size()<<" "<<harmed<<" "<<damaged()<<" "
        <<chrono::duration<double>(chrono::steady_clock::now()-start).count()<<"\n";
}

// Shortcuts must not undo the work. Nets that cost a spoke keep their unsmoothed tracks.
void polish(){
    if(spots.empty()){polish::finish();return;}
    int best=judge();
    vector<Net> rough=nets;
    polish::finish();
    for(int round=0;round<4&&judge()>best;round++){
        set<int> guilty;
        for(auto& n:nets)for(int p:n.painted)centre[p]=n.id;
        for(auto& s:spots)if(s.score)guilty.merge(reserve(s,3));
        for(auto& n:nets)for(int p:n.painted)centre[p]=0;
        while(!marks.empty()){grid[marks.back().first].thermal=marks.back().second;marks.pop_back();}
        bool more=true;
        while(more){
            more=false;
            for(size_t i=0;i<nets.size();i++)if(guilty.count(nets[i].id)&&nets[i].paths!=rough[i].paths){
                paint(nets[i],-1);nets[i]=rough[i];paint(nets[i],1);more=true;
            }
            // The space may be taken by another shortcut. Then that one goes too.
            for(auto& n:nets){
                paint(n,-1);
                if(any_of(n.painted.begin(),n.painted.end(),[](int p){return grid[p].used;}))guilty.insert(n.id);
                paint(n,1);
            }
        }
    }
    if(judge()>best){
        for(auto& n:nets)paint(n,-1);
        nets=rough;
        for(auto& n:nets)paint(n,1);
    }
}

// The verdict on every pad, to compare it with the board KiCad has filled.
void report(){
    judge();
    for(auto& s:spots){
        double x=0,y=0;
        for(auto& p:s.ring){x+=p.x/s.ring.size();y+=p.y/s.ring.size();}
        cout<<x+originX<<" "<<y+originY<<" "<<pours[s.pour].l<<" "<<s.need<<" "<<s.joined<<" "<<s.shown<<" "<<s.score;
        for(int c:s.piece)cout<<" "<<(c?c==s.home?1:2:0);
        cout<<"\n";
    }
}

// Take up a finished board again. The file holds the paths of all nets.
bool resume(const char* name){
    ifstream src(name);
    string line;
    if(!src)return false;
    while(getline(src,line)){
        istringstream data(line);
        string net;int w,x,y,l,prev=-1;
        if(!(data>>net>>w)||w!=widthUm)return false;
        auto n=find_if(nets.begin(),nets.end(),[&](const Net& q){return q.name==net;});
        if(n==nets.end())return false;
        vector<int> path;
        while(data>>x){
            if(!(data>>y>>l)||!field::anchor(x,y)||(l!=0&&l!=2&&l!=3))return false;
            int p=at(x,y,l);
            if(prev>=0&&prev/N==l){
                int dx=x-X(prev),dy=y-Y(prev),steps=max(abs(dx),abs(dy));
                if(l==3||(dx&&dy&&abs(dx)!=abs(dy)))return false;
                for(int k=1;k<steps;k++)path.push_back(prev+k*((dx>0)-(dx<0)+W*((dy>0)-(dy<0))));
            }else if(prev>=0&&prev%N!=p%N)return false;
            path.push_back(p);
            prev=p;
        }
        if(!data.eof()||path.empty())return false;
        n->painted.insert(n->painted.end(),path.begin(),path.end());
        n->paths.push_back(move(path));
    }
    for(auto& n:nets)paint(n,1);
    return true;
}
}
