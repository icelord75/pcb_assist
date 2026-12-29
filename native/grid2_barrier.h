#pragma once
// Wide gaps between groups of nets ('group NET NUMBER', 'apart A B UM' and 'pool' in the input), as src/barriers.py finds them.
// A track pays for every step nearer to another group than that. It is a price and no rule: where a part brings two groups
// together a track must get out, and a board that cannot keep a gap is still routed. barriers.py has the last word.
// Without 'apart' lines nothing runs.
struct Net;
namespace barrier {
struct Copper { int id,layer; double x,y,u,v,r; bool rect; };   // r in mm
struct Pool { int group,layer; vector<int> against; vector<pair<double,double>> ring; };
constexpr int price=100,rim=20,most=31;        // of a step, a straight one costs 10. rim: only the full width of a wide net is too close
inline vector<Copper> fixed;
inline vector<Pool> pools;
inline map<int,int> group;                     // net id
inline map<pair<int,int>,double> apart;        // mm
inline bool on=false;
inline int count=0;
inline vector<uint32_t> near;                  // layers 0 and 2: a bit for every group that fixed copper keeps away
inline vector<vector<unsigned short>> taken;   // per group: how much copper of others is too close
inline vector<vector<vector<int>>> discs;      // [size of the copper][target group and own group], half length of every row
inline map<int,int> sizes;                     // um of the copper -> row of discs
using Rim=vector<pair<int,int>>;
inline Rim around;                             // the edge of a via, seen from its centre
inline map<int,Rim> rims;                      // net id: the same for the tracks of a wide net
inline bool still=false;                       // the copper is only lifted to look below it

inline int plane(int p){return p<N?p:p-N;}
inline int groupOf(int id){auto it=group.find(id);return it==group.end()?-1:it->second;}
inline double need(int a,int b){auto it=apart.find(minmax(a,b));return it==apart.end()?0:it->second;}

inline bool read(istream& in,const string& cmd){
    if(cmd=="group"){
        int id,g;
        if(!(in>>id>>g)||id<=0||g<0||g>=most)return false;
        group[id]=g;count=max(count,g+1);
        return true;
    }
    if(cmd=="apart"){
        int a,b,um;
        if(!(in>>a>>b>>um)||a<0||b<=a||b>=most||um<1||um>20000)return false;
        apart[{a,b}]=um/1000.;
        return true;
    }
    Pool q;
    size_t groups,points;
    if(!(in>>q.group>>q.layer>>groups)||q.group<0||q.group>=most||(q.layer!=0&&q.layer!=2)||groups>most)return false;
    q.against.resize(groups);
    for(int& g:q.against)if(!(in>>g)||g<0||g>=most)return false;
    if(!(in>>points)||points<3||points>10000000)return false;
    for(size_t i=0;i<points;i++){
        double x,y,u=0,v=0;
        if(!(in>>x>>y)||!field::localize(x,y,u,v))return false;
        q.ring.push_back({x,y});
    }
    pools.push_back(move(q));
    return true;
}
inline void keep(int id,int layer,double x,double y,double u,double v,double r,bool rect){
    if(id>0)fixed.push_back({id,layer,x,y,u,v,r,rect});
}
inline void close(const Copper& c,double reach,uint32_t bit){ // reach in mm from the copper
    const double dx=c.u-c.x,dy=c.v-c.y,s=dx*dx+dy*dy,span=(c.r+reach)/pitch;
    for(int j=max(0,int(min(c.y,c.v)-span));j<=min(H-1,int(max(c.y,c.v)+span)+1);j++)
    for(int i=max(0,int(min(c.x,c.u)-span));i<=min(W-1,int(max(c.x,c.u)+span)+1);i++){
        const double t=s?clamp(((i-c.x)*dx+(j-c.y)*dy)/s,0.,1.):0;
        const double a=(c.rect?clamp(double(i),c.x,c.u):c.x+t*dx)-i,b=(c.rect?clamp(double(j),c.y,c.v):c.y+t*dy)-j;
        if(a*a+b*b<span*span-eps)for(int l:{0,1})if(c.layer==3||c.layer==2*l)near[i+W*j+l*N]|=bit;
    }
}
inline void fill(const Pool& q,uint32_t bit){
    const size_t n=q.ring.size();
    vector<double> xs;
    for(int j=0;j<H;j++){
        xs.clear();
        for(size_t i=0,k=n-1;i<n;k=i++){
            auto [x,y]=q.ring[k];auto [u,v]=q.ring[i];
            if((y>j)!=(v>j))xs.push_back(x+(u-x)*(j-y)/(v-y));
        }
        sort(xs.begin(),xs.end());
        for(size_t i=0;i+1<xs.size();i+=2)
            for(int a=max(0,int(ceil(xs[i]))),b=min(W-1,int(floor(xs[i+1])));a<=b;a++)near[a+W*j+q.layer/2*N]|=bit;
    }
}
template<class Nets> void setup(const Nets& nets,const map<int,int>& wide){
    if(apart.empty()||group.empty())return;
    const auto bytes=uint64_t(N)*2*(sizeof(uint32_t)+count*sizeof(unsigned short)),available=available_bytes();
    if(bytes>available-available/4){cerr<<"@barrier no memory\n";return;}
    near.assign(2*N,0);
    for(auto& c:fixed)if(const int g=groupOf(c.id);g>=0)
        for(int b=0;b<count;b++)if(const double mm=need(g,b))close(c,mm+radius,1u<<b);
    for(auto& q:pools)for(int b:q.against)if(const double mm=need(q.group,b)){
        fill(q,1u<<b);
        for(size_t i=0,k=q.ring.size()-1;i<q.ring.size();k=i++)
            close({1,q.layer,q.ring[k].first,q.ring[k].second,q.ring[i].first,q.ring[i].second,0,false},mm+radius,1u<<b);
    }
    vector<Copper>().swap(fixed);vector<Pool>().swap(pools);
    taken.assign(count,vector<unsigned short>(2*N));
    auto size=[&](double half){
        const int um=lround(half*1000);
        if(!sizes.emplace(um,discs.size()).second)return;
        discs.emplace_back(count*count);
        for(int a=0;a<count;a++)for(int b=0;b<count;b++)if(const double mm=need(a,b)){
            const double d=(half+mm+radius-eps)/pitch;
            const int span=int(d);
            for(int j=-span;j<=span;j++)discs.back()[a*count+b].push_back(int(sqrt(d*d-j*j)));
        }
    };
    size(radius);size(viaRadius);
    const double turn=acos(-1.)/4;                      // M_PI is missing on Windows
    auto circle=[&](double half){                       // the maps are made for a track of the usual width
        Rim cells;
        if(const double far=(half-radius)/pitch;far>0)for(int k:{0,1,2,3,4,5,6,7})
            cells.push_back({int(lround(cos(k*turn)*far)),int(lround(sin(k*turn)*far))});
        else cells={{0,0}};
        return cells;
    };
    for(auto& n:nets)if(auto it=wide.find(n.id);it!=wide.end()){
        const double half=max(radius,min(it->second,4000)/2000.);
        size(half);
        if(half>radius)rims[n.id]=circle(half);
    }
    around=circle(viaRadius);
    on=true;
}
inline bool hit(int q,int g){return near[q]>>g&1||taken[g][q];}
inline bool hit(int p,int layer,const Rim& cells,int g){ // p on the first layer
    const int x=p%W,y=p/W;
    return any_of(cells.begin(),cells.end(),[&](const pair<int,int>& c){
        const int i=x+c.first,j=y+c.second;
        return i>=0&&i<W&&j>=0&&j<H&&hit(i+W*j+layer*N,g);
    });
}
inline int extra(int p,int id){
    if(!on)return 0;
    const int g=groupOf(id);
    if(g<0)return 0;
    if(p>=3*N)return hit(p-3*N,0,around,g)||hit(p-3*N,1,around,g)?4*price:0;
    if(hit(plane(p),g))return price;
    // Where the full width of the net has no room, optimize.py leaves the track narrow. That loses nothing.
    const auto it=rims.find(id);
    return it!=rims.end()&&hit(p%N,p>=N,it->second,g)?rim:0;
}
inline void paint(const vector<int>& cells,int id,int val,const map<int,int>& wide){
    if(!on||still)return;
    const int g=groupOf(id);
    if(g<0)return;
    auto it=wide.find(id);
    const int track=sizes.at(lround(1000*(it==wide.end()?radius:max(radius,min(it->second,4000)/2000.)))),via=sizes.at(lround(viaRadius*1000));
    for(int p:cells){
        // Every eleventh cell in any direction is dense enough for discs of 2 mm and more.
        if(p<3*N&&(X(p)+3*Y(p))%11)continue;
        for(int b=0;b<count;b++){
            const auto& disc=discs[p<3*N?track:via][g*count+b];
            if(disc.empty())continue;
            const int x=X(p),y=Y(p),span=int(disc.size())/2;
            for(int l:{0,1})if(p>=3*N||p/N==2*l)for(int j=max(-span,-y);j<=min(span,H-1-y);j++){
                auto row=taken[b].data()+l*N+W*(y+j);
                for(int i=max(0,x-disc[j+span]),r=min(W-1,x+disc[j+span]);i<=r;i++)row[i]+=val;
            }
        }
    }
}
// Whether the extra passes for the gaps have to end: the user waits for a pause, or run_state.engine() soon stops the
// router, and then the board that is already solved would be lost.
inline bool hurry(){
    static const auto began=chrono::steady_clock::now();
    static const char *gate=getenv("PCB_PAUSE"),*limit=getenv("PCB_LIMIT");
    static const double most=limit?.7*atof(limit):0;
    return gate&&ifstream(gate)||most>0&&chrono::duration<double>(chrono::steady_clock::now()-began).count()>most;
}
// How many steps of a net are too close to other groups. Its own copper does not count.
inline int broken(const vector<int>& cells,int id){
    return !on||groupOf(id)<0?0:int(count_if(cells.begin(),cells.end(),[&](int p){return extra(p,id)>rim;}));
}
}
