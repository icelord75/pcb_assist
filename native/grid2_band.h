#pragma once
// Shortest directed sweep through a narrow strip. This is a candidate generator.
// Host and CUDA implementations share tie-breaking and integer costs.
#include <cstdint>
#include <vector>
#include <algorithm>
namespace band {
constexpr int width=256, mid=width/2, infinity=1000000000, maxlen=8192;
struct Row { int shift; }; // signed change in strip centre
struct CellCost { int enter[2], via; unsigned blocked; };
struct State { int g,dir; };
struct Choice { State state; unsigned char code; };
#ifdef __CUDACC__
#define BAND_INLINE __host__ __device__ __forceinline__
#else
#define BAND_INLINE inline
#endif
BAND_INLINE Choice advance(const State* previous,const CellCost& cell,int x,int layer,int shift){
    Choice best{{infinity,9},255};
    if(cell.enter[layer]>=infinity)return best;
    for(int dir=-1;dir<=1;dir++){
        int u=x+shift-dir;
        if(unsigned(u)>=width || (cell.blocked & (1u<<(dir+1))))continue;
        State old=previous[u];
        if(old.g>=infinity)continue;
        int g=old.g+cell.enter[layer]+(dir?14:10)+(old.dir!=9 && old.dir!=dir?24:0);
        if(g<best.state.g)best={{g,dir},(unsigned char)(dir+1)};
    }
    return best;
}
BAND_INLINE Choice cross(Choice best,State other,int via){
    if(other.g<infinity && via<infinity && other.g+via<best.state.g)
        best={{other.g+via,8},(unsigned char)4};
    return best;
}
#ifdef GRID2_MULTI
constexpr int variants=8;
inline int destination=2; // 2 means either copper layer
BAND_INLINE CellCost restrictLayer(CellCost c,int v,int t,int n){
    if(v==1)c.via=infinity;
    if(v>=2 && t==1+(n-1)*(v/2)/4){
        c.enter[1-(v%2)]=infinity;
        c.via=infinity;
    }
    return c;
}
inline int bestPrice(const int* scores,int dest){
    return dest==2?(scores[0]<scores[1]?scores[0]:scores[1]):scores[dest];
}
#endif
#undef BAND_INLINE
#ifdef GRID2_MULTI
inline void single(
#else
inline void cpu(
#endif
const Row* rows,const CellCost* cells,int n,int start,unsigned char* trace,int* result){
    State last[2][width];
    for(int l=0;l<2;l++)for(int x=0;x<width;x++)last[l][x]={l==start&&x==mid?0:infinity,9};
    for(int t=1;t<=n;t++){
        Choice v[2][width];
        for(int l=0;l<2;l++)for(int x=0;x<width;x++)
            v[l][x]=advance(last[l],cells[t*width+x],x,l,rows[t].shift);
        for(int l=0;l<2;l++)for(int x=0;x<width;x++){
            auto best=cross(v[l][x],v[1-l][x].state,cells[t*width+x].via);
            last[l][x]=best.state;
            trace[(t*2+l)*width+x]=best.code;
        }
    }
    for(int l=0;l<2;l++)result[l]=last[l][mid].g;
}
#ifdef GRID2_MULTI
inline void cpu(const Row* rows,const CellCost* cells,int n,int start,unsigned char* trace,int* result){
    single(rows,cells,n,start,trace,result);
    std::vector<CellCost> tmp((n+1)*width);
    std::vector<unsigned char> back(tmp.size()*2);
    for(int v=1;v<variants;v++){
        for(int i=width;i<int(tmp.size());i++)tmp[i]=restrictLayer(cells[i],v,i/width,n);
        int scores[2];
        single(rows,tmp.data(),n,start,back.data(),scores);
        if(bestPrice(scores,destination)<bestPrice(result,destination)){
            result[0]=scores[0];result[1]=scores[1];
            std::copy(back.begin(),back.end(),trace);
        }
    }
}
#endif
#ifdef GRID2_CUDA
bool gpu(const Row*,const CellCost*,int,int,unsigned char*,int*);
#endif
}
