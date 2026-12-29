#include "../native/band_wire.h"
#include <cassert>
#include <cstdlib>
using namespace band;
int main(){
    Packed p;
    assert(pack({{0,65534},infinity,7},1,p));
    assert(p.a==0&&p.b==65534&&p.via==65535&&p.flags==23);
    assert(!pack({{65535,0},0,0},0,p));
    assert(!pack({{0,0},-1,0},0,p));
    assert(!pack({{0,0},0,0},2,p));
    Row rows[2]{};
    CellCost cells[2*width]{};
    unsigned char trace[4*width]{};
    int costs[2]{};
    setenv("PCB_BAND_SOCKET","/nonexistent/pcb-assist.sock",1);
    assert(!gpu(rows,cells,1,0,trace,costs));
    assert(!gpu(rows,cells,maxlen+1,0,trace,costs));
}
