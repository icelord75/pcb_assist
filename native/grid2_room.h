#pragma once
// Room for the full width of nets with a wider class ('wide UM' in the input). All tracks are searched and
// written at the base width. A wide net only pays extra where its full width would not fit, and any other
// net pays for coming so close that it would not. Nothing here counts as a conflict, so it can never keep
// the board from being solved. Without 'wide' lines nothing runs.
int soft(int p,int id);
bool route(Net &n);
void paint(Net &n,int val);
namespace room {
struct Shape { double x,y,u,v,r; };       // r in mm, with what its clearance exceeds the common gap by
struct Kept { int id,layer; Shape at; bool rect; };
struct Near { int id=0; unsigned short first=65535,other=65535; }; // um to the nearest fixed copper, and to that of any other net
inline vector<Kept> fixed;
inline map<int,int> wanted;               // net id, class width in um
inline bool on=false;
inline int own=0,entry=0,hole=0;           // cost of a cell for the wide net, for its neighbours, for their vias
inline vector<double> half{0};            // mm, [0] is the base width
inline vector<unsigned char> kind;        // of every net id
inline vector<Near> near;                 // layers 0 and 2
inline vector<vector<unsigned short>> taken; // per kind: how much foreign copper is too close
inline vector<unsigned short> holes;      // the same for a via of a base net
using Disc=vector<int>;                   // half length of every row
inline vector<vector<Disc>> discs;        // [kind, last one a via][target kind, last one a via]

inline void keep(int id,int layer,Shape s,bool rect){fixed.push_back({id,layer,s,rect});}
inline int plane(int p){return p<N?p:p-N;}
inline double need(int k){return (gap+half[k])*1000-.5;}
inline bool fits(int p,int id,int k){
    const Near& a=near[plane(p)];
    return (a.id==id?a.other:a.first)>=need(k);
}
inline int kindOf(int id){return unsigned(id)<kind.size()?kind[id]:0;}
inline int tight(int p,int id){
    if(!on)return 0;
    if(p>=3*N)return holes[p-3*N]?hole:0;
    const int k=kindOf(id);
    if(!k)return taken[0][plane(p)]?entry:0;
    return taken[k][plane(p)]||!fits(p,id,k)?own:0;
}

inline int extra(int p,int id){return tight(p,id)+barrier::extra(p,id);}

// A cell keeps only its cheapest way, not the direction of it. Straight on from the edge of the room is
// dearer by a bend than slipping out again a step further, so without this no track would ever step aside.
inline bool leaves(int from,int p,int id){return (on||barrier::on)&&from>=0&&extra(from,id)&&!extra(p,id);}

inline void note(int id,int layer,int i,int j,double d){
    const auto um=(unsigned short)clamp(d*1000,0.,65534.);
    for(int l:{0,1})if(layer==3||layer==2*l){
        Near& a=near[i+W*j+l*N];
        if(a.id==id)a.first=min(a.first,um);
        else if(um<a.first)a.other=a.first,a.first=um,a.id=id;
        else a.other=min(a.other,um);
    }
}
inline void place(const Kept& k,double reach){
    auto [x,y,u,v,r]=k.at;
    const double dx=u-x,dy=v-y,s=dx*dx+dy*dy,span=(r+reach)/pitch;
    for(int j=max(0,int(min(y,v)-span));j<=min(H-1,int(max(y,v)+span)+1);j++){
        double lo=min(x,u),hi=max(x,u);
        // A strip around the segment, not the whole box of a long diagonal.
        if(!k.rect&&dy){
            const double a=x+dx*clamp((j-span-y)/dy,0.,1.),b=x+dx*clamp((j+span-y)/dy,0.,1.);
            lo=min(a,b);hi=max(a,b);
        }
        for(int i=max(0,int(lo-span));i<=min(W-1,int(hi+span)+1);i++){
            const double t=s?clamp(((i-x)*dx+(j-y)*dy)/s,0.,1.):0;
            const double a=(k.rect?clamp(double(i),x,u):x+t*dx)-i,b=(k.rect?clamp(double(j),y,v):y+t*dy)-j;
            if(a*a+b*b<span*span)note(k.id,k.layer,i,j,sqrt(a*a+b*b)*pitch-r);
        }
    }
}
// Called once with the whole input. Too little memory only costs the reservation.
inline void setup(){
    map<int,int> widths; // of the routed nets
    for(auto& n:nets)if(auto it=wanted.find(n.id);it!=wanted.end()&&it->second>widthUm)widths[it->second]=0;
    if(widths.empty()){vector<Kept>().swap(fixed);return;}
    // Every kind has a map of its own. Merge the closest widths into the larger one.
    vector<int> kinds;
    for(auto& w:widths)kinds.push_back(w.first);
    while(kinds.size()>3){
        size_t best=0;
        for(size_t i=1;i+1<kinds.size();i++)if(1LL*kinds[i+1]*kinds[best]<1LL*kinds[best+1]*kinds[i])best=i;
        kinds.erase(kinds.begin()+best);
    }
    const auto bytes=uint64_t(N)*(2*sizeof(Near)+(2*(kinds.size()+1)+1)*sizeof(short)),available=available_bytes();
    if(bytes>available-available/4){cerr<<"@room no memory\n";return;}
    half={radius};
    for(int w:kinds)half.push_back(min(w,4000)/2000.);
    int top=0;
    for(auto& n:nets)top=max(top,n.id);
    kind.assign(top+1,0);
    for(auto& n:nets)if(auto it=wanted.find(n.id);it!=wanted.end()&&it->second>widthUm)
        kind[n.id]=1+(lower_bound(kinds.begin(),kinds.end(),it->second)-kinds.begin());
    near.resize(2*N);
    const double reach=gap+half.back()+pitch;
    for(auto& k:fixed)place(k,reach);
    vector<Kept>().swap(fixed);
    const double border=edge-gap;
    if(contour::rings.empty()){
        const double l=leftEdge/pitch-originX,r=rightEdge/pitch-originX,t=topEdge/pitch-originY,b=bottomEdge/pitch-originY;
        for(Shape s:{Shape{l,t,r,t,border},{r,t,r,b,border},{l,b,r,b,border},{l,t,l,b,border}})place({-1,3,s,false},reach);
    }
    for(auto& ring:contour::rings)for(size_t i=0,j=ring.size()-1;i<ring.size();j=i++)
        place({-1,3,{ring[j].x,ring[j].y,ring[i].x,ring[i].y,border+contour::tolerance},false},reach);
    taken.assign(half.size(),vector<unsigned short>(2*N));
    holes.assign(N,0);
    vector<double> size=half;
    size.push_back(viaRadius);
    const int via=half.size();
    discs.assign(via+1,vector<Disc>(via+1));
    for(int a=0;a<=via;a++)for(int b=0;b<=via;b++){
        if((!a||a==via)&&(!b||b==via))continue; // the base geometry is a hard rule already
        const double d=(size[a]+size[b]+gap-eps)/pitch;
        const int span=int(d);
        for(int j=-span;j<=span;j++)discs[a][b].push_back(int(sqrt(d*d-j*j)));
    }
    on=true;
}
inline void imprint(vector<unsigned short>& layer,int shift,int p,const Disc& disc,int val){
    const int x=X(p),y=Y(p),span=int(disc.size())/2;
    for(int j=max(-span,-y);j<=min(span,H-1-y);j++){
        auto row=layer.data()+shift+W*(y+j);
        for(int i=max(0,x-disc[j+span]),r=min(W-1,x+disc[j+span]);i<=r;i++)row[i]+=val;
    }
}
inline void paint(const vector<int>& cells,int id,int val){
    barrier::paint(cells,id,val,wanted);
    if(!on)return;
    const int k=kindOf(id),via=half.size();
    for(int p:cells){
        if(p>=3*N){
            for(int b=1;b<via;b++)for(int l:{0,1})imprint(taken[b],l*N,p,discs[via][b],val);
            continue;
        }
        // Every fifth cell in any direction is dense enough for discs of this size.
        if((X(p)+2*Y(p))%5)continue;
        // Nothing to reserve where fixed copper keeps the track narrow anyway.
        const int a=k&&fits(p,id,k)?k:0;
        for(int b=!a;b<via;b++)imprint(taken[b],p<N?0:N,p,discs[a][b],val);
        if(a)imprint(holes,0,p,discs[a][via],val);
    }
}
// The preference gives way when the negotiation gets stuck or takes long.
inline void ease(int stalled,int pass){
    const int cost=pass>=40||stalled>=12?0:stalled<6?12:6;
    own=entry=cost;hole=8*cost;
}
// The price of the paths of a net without its own copper on the map, -1 if they break a clearance.
inline long long price(const Net& n){
    long long sum=0;
    for(auto& v:n.paths)for(size_t i=0;i<v.size();i++){
        const int p=v[i],last=i?p-v[i-1]:0;
        if(grid[p].used)return -1;
        sum+=soft(p,n.id);
        if(p/N==3)sum+=470;
        else if(i&&v[i-1]/N==p/N){
            sum+=X(p)!=X(v[i-1])&&Y(p)!=Y(v[i-1])?14:10;
            if(i>1&&v[i-2]/N==p/N&&v[i-1]-v[i-2]!=last)sum+=24;
        }
    }
    return sum;
}
inline bool crowded(const Net& n){
    return barrier::broken(n.painted,n.id)||on&&any_of(n.painted.begin(),n.painted.end(),[&](int p){return p>=3*N?holes[p-3*N]:taken[kindOf(n.id)][plane(p)];});
}
// The board is solved. Lead the nets that still stand in each other's room around it, one at a time and
// only for a better route that touches nothing.
inline void refine(){
    if(!on&&!barrier::on)return;
    for(auto& c:grid)c.hist=0;
    const int before=penalty;
    ease(0,0);
    penalty=10000;
    int tried=0,kept=0;
    bool more=true;
    for(int round=0;more&&round<3;round++){
        more=false;
        for(auto& n:nets){
            ::paint(n,-1);
            if(crowded(n)){
                Net old=n;
                const auto cost=price(n);
                ++tried;
                const long long now=route(n)?price(n):-1;
                if(now<0||(cost>=0&&now>=cost))n=move(old);
                else{more=true;++kept;}
            }
            ::paint(n,1);
        }
    }
    penalty=before;
    cerr<<"@room_moves "<<tried<<" "<<kept<<"\n";
}
// Length of the wide nets in mm: all of it, what fixed copper leaves wide, what stays wide on this board.
inline void report(){
    if(!on)return;
    double all=0,open=0,full=0;
    for(auto& n:nets)if(const int k=kindOf(n.id)){
        ::paint(n,-1);
        for(auto& v:n.paths)for(size_t i=1;i<v.size();i++)if(v[i]/N!=3&&v[i-1]/N==v[i]/N){
            const double mm=pitch*(X(v[i])!=X(v[i-1])&&Y(v[i])!=Y(v[i-1])?sqrt(2.):1);
            all+=mm;
            if(fits(v[i],n.id,k)){open+=mm;if(!taken[k][plane(v[i])])full+=mm;}
        }
        ::paint(n,1);
    }
    cerr<<"@room "<<all<<" "<<open<<" "<<full<<"\n";
}
}
