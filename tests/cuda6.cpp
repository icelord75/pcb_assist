#include "../native/grid2_band.h"
#include <cassert>
#include <random>
using namespace band;
int main(){
    CellCost c={{10,11},470,0};
    assert(restrictLayer(c,1,1,17).via==infinity);
    for(int v=2;v<variants;v++){
        int t=1+4*(v/2);
        auto a=restrictLayer(c,v,t,17);
        assert(a.enter[v%2]==10+v%2 && a.enter[1-v%2]==infinity && a.via==infinity);
        assert(restrictLayer(c,v,t+1,17).via==470);
    }
    constexpr int n=32;
    std::vector<Row> r(n+1);
    std::vector<CellCost> cells((n+1)*width,{{0,0},470,0});
    std::vector<unsigned char> ref(cells.size()*2),actual(ref.size());
    int a[2],b[2],wins=0;
    std::mt19937 rng(600);
    for(int j=0;j<120;j++){
        destination=j%3;
        single(r.data(),cells.data(),n,j%2,ref.data(),a);
        cpu(r.data(),cells.data(),n,j%2,actual.data(),b);
        assert(bestPrice(b,destination)<=bestPrice(a,destination));
        if(bestPrice(b,destination)==bestPrice(a,destination))assert(actual==ref);
        else wins++;
        for(auto& cell:cells){
            cell.enter[0]=rng()%60;
            cell.enter[1]=rng()%60;
            cell.via=20;
        }
    }
    assert(wins>0);
}
