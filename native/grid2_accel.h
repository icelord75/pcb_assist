#pragma once
#include "grid2_band.h"
namespace band {
struct Statistics {
    long long tries=0,accepted=0,failed=0;
    double seconds=0,kernel_io=0;
    ~Statistics(){
        if(tries)cerr<<"@band attempts "<<tries<<" accepted "<<accepted<<" unavailable "<<failed
                     <<" elapsed "<<seconds<<" solve_io "<<kernel_io<<"\n";
    }
};
inline Statistics stats;
inline double clock_s(){return chrono::duration<double>(chrono::steady_clock::now().time_since_epoch()).count();}
struct Timer {double began=clock_s();~Timer(){stats.seconds+=clock_s()-began;}};
inline int threshold(){
    const char* value=getenv("PCB_BAND_POPS");
    return value?clamp(atoi(value),1,10000000):65000;
}
inline bool enabled(){
    const char* value=getenv("PCB_BAND");
    return value && (string(value)=="cpu" || string(value)=="cuda");
}
inline int dirIndex(int dx,int dy){
    for(int j=0;j<8;j++)if(dirs[j]==dx+dy*W)return j;
    return -1;
}
// Re-evaluate the returned candidate entirely on the host. pre[] and the
// suspended A* search stay untouched until the whole candidate is verified.
bool verify(const vector<int>& path,int id,const vector<int>& vias,int expected){
    long long g=0;
    vector<int> added;
    int prev=0;
    for(size_t k=1;k<path.size();k++){
        int p=path[k-1],q=path[k];
        if(unsigned(q)>=M || (q/N!=0&&q/N!=2) || !ok(grid[q],id))return false;
        if(p/N==q/N){
            int x=X(q)-X(p),y=Y(q)-Y(p);
            if(abs(x)>1||abs(y)>1)return false;
            int j=dirIndex(x,y);
            if(j<0||!passable(p,j,id))return false;
            g+=(j%2?14:10)+(prev&&prev!=q-p?24:0)+cost(grid[q],penalty)+room::extra(q,id);
        }else{
            if(p%N!=q%N)return false;
            int vp=p%N+3*N;
            auto close=[&](int v){return abs(X(v)-X(vp))*pitch<2*viaRadius-eps &&
                                         abs(Y(v)-Y(vp))*pitch<2*viaRadius-eps;};
            if(!ok(grid[vp],id)||any_of(vias.begin(),vias.end(),close)||
               any_of(added.begin(),added.end(),close))return false;
            added.push_back(vp);
            g+=470+cost(grid[vp],penalty*6)+room::extra(vp,id);
        }
        prev=q-p;
    }
    return g==expected;
}
int attempt(const Net& net,Pad target,const vector<int>& vias,int nearest,int bound){
    if(stats.failed)return -1;
    int src=-1;
    for(int p:net.tree)if(oct(p,target.p)+(target.thru||p/N==target.p/N?0:180)==nearest){src=p;break;}
    if(src<0)return -1;
    int dx=X(target.p)-X(src),dy=Y(target.p)-Y(src);
    bool horizontal=abs(dx)>=abs(dy);
    int main=horizontal?dx:dy,side=horizontal?dy:dx;
    int len=abs(main),sign=main<0?-1:1;
    if(len<30||len>maxlen)return -1;
    Timer timer;
    ++stats.tries;
    static vector<CellCost> cells;
    static vector<Row> rows;
    static vector<unsigned char> trace;
    rows.resize(len+1);
    cells.resize((len+1)*width);
    trace.resize((len+1)*2*width);
    auto offset=[&](int t){return int((1LL*side*t+(side<0?-len/2:len/2))/len);};
    auto point=[&](int t,int x,int l){
        int u=sign*t,v=offset(t)+x-mid;
        int a=X(src)+(horizontal?u:v),b=Y(src)+(horizontal?v:u);
        return unsigned(a)<W && unsigned(b)<H ? at(a,b,2*l):-1;
    };
    int direction[3];
    for(int d=-1;d<=1;d++)direction[d+1]=dirIndex(horizontal?sign:d,horizontal?d:sign);
    bool checkEdges=!contour::blocked[0].empty()||!steps::closed.empty();
    for(int t=1;t<=len;t++){
        rows[t].shift=offset(t)-offset(t-1);
        for(int x=0;x<width;x++){
            int p=point(t,x,0);
            auto &c=cells[t*width+x];
            c={{infinity,infinity},infinity,0};
            if(p<0)continue;
            for(int l=0;l<2;l++){
                const Cell& v=grid[p+2*l*N];
                if(ok(v,net.id))c.enter[l]=cost(v,penalty)+room::extra(p+2*l*N,net.id);
            }
            if(c.enter[0]<infinity&&c.enter[1]<infinity&&ok(grid[p+3*N],net.id))
                c.via=470+cost(grid[p+3*N],penalty*6)+room::extra(p+3*N,net.id);
            if(checkEdges)for(int j=0;j<3;j++){
                int from=p-dirs[direction[j]];
                if(unsigned(from)>=N||!passable(from,direction[j],net.id)||!passable(from+2*N,direction[j],net.id))c.blocked|=1u<<j;
            }
        }
    }
    int result[2]={infinity,infinity};
#ifdef GRID2_MULTI
    destination=target.thru?2:target.p/N/2;
#endif
    double start=clock_s();
    if(string(getenv("PCB_BAND"))=="cpu")
        cpu(rows.data(),cells.data(),len,src/N/2,trace.data(),result);
    else{
#ifdef GRID2_CUDA
        if(!gpu(rows.data(),cells.data(),len,src/N/2,trace.data(),result)){
            ++stats.failed;return -1;
        }
#else
        ++stats.failed;return -1;
#endif
    }
    stats.kernel_io+=clock_s()-start;
    int layer=target.thru?(result[1]<result[0]):target.p/N/2;
    int price=result[layer];
    if(price>=infinity || price>bound || price>nearest*15/10+500)return -1;
    int t=len,x=mid;
    vector<int> path;
    while(t>0){
        if(unsigned(x)>=width||path.size()>size_t(2*len))return -1;
        int p=point(t,x,layer);
        if(p<0)return -1;
        path.push_back(p);
        unsigned code=trace[(2*t+layer)*width+x];
        if(code==4){layer^=1;continue;}
        if(code>2)return -1;
        x+=rows[t].shift-(int(code)-1);
        --t;
    }
    if(x!=mid||layer!=src/N/2)return -1;
    path.push_back(src);
    reverse(path.begin(),path.end());
    if(!verify(path,net.id,vias,price))return -1;
    pre[src]=-1;
    for(size_t i=1;i<path.size();i++)pre[path[i]]=path[i-1];
    ++stats.accepted;
    return path.back();
}
}
