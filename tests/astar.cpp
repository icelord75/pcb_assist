#include <bits/stdc++.h>
using namespace std;
#define main grid_program
#define GRID2_FAST
#include "../native/grid2.cpp"
#undef main
#include <cassert>
int main(){
    fastpath::Heap heap;
    priority_queue<Step> reference;
    mt19937 rng(1984);
    for(int i=0;i<100000;i++){
        if(reference.empty()||rng()%5<3){
            Step s{i,int(rng()%100),int(rng()%500)};
            heap.push(s);reference.push(s);
        }else{
            auto a=heap.top(),b=reference.top();
            assert(a.f==b.f&&a.g==b.g);
            heap.pop();reference.pop();
        }
    }
    while(!reference.empty()){
        assert(heap.top().f==reference.top().f&&heap.top().g==reference.top().g);
        heap.pop();reference.pop();
    }
    assert(heap.empty());
    assert(fastpath::skip(100,76)&&!fastpath::skip(100,75));
    assert(!fastpath::outside(30,0,30));
    assert(fastpath::outside(631,0,30));
    assert(fastpath::outside(1,INT_MAX,30));

    // The only passage is outside the initial envelope on both layers.
    setenv("PCB_ASTAR","all",1);
    W=32;H=110;N=W*H;M=4*N;
    dirs={1,W+1,W,W-1,-1,-W-1,-W,1-W};
    grid.resize(M);goal.resize(M);mark.resize(M);pre.resize(M);dist0.resize(M);
    for(auto& cell:grid)cell.stop=-1;
    for(int y=1;y<H-1;y++)for(int x=1;x<W-1;x++)
        if(x!=15||y>=100)grid[at(x,y,0)].stop=0;
    Net n{};n.id=1;
    n.pads={{at(10,5,0),false,"A.1"},{at(20,5,0),false,"B.1"}};
    assert(route(n));
    assert(fastpath::stats.retries==1);
    assert(n.paths.size()==1);
    assert(any_of(n.paths[0].begin(),n.paths[0].end(),[](int p){return Y(p)>=100;}));
    for(int p:n.paths[0])assert(grid[p].stop==0);
}
