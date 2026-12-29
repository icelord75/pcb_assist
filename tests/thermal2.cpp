#include <bits/stdc++.h>
#define GRID2_FAST
#define GRID2_RELIEF
#define GRID2_RELIEF_POST
#define main grid_entry
#include "../native/grid2.cpp"
#undef main
int main(int argc,char**argv){
    assert(argc==2);
    W=H=120;N=W*H;M=4*N;
    dirs={1,W+1,W,W-1,-1,-W-1,-W,1-W};
    grid.resize(M);pre.resize(M);mark.resize(M);dist0.resize(M);goal.resize(M);
    radius=.05;viaRadius=.3;gap=.2;widthUm=100;
    originX=-4;originY=-3;
    string folder=argv[1],mapfile=folder+"/map";
    ofstream(mapfile)<<"1 0 50 50 60 50 4\n";
    assert(relief::load(mapfile.c_str(),false));
    int p=at(54,53,0);
    assert(relief::extra(p,1)==0&&relief::extra(p,2)==6);
    assert(relief::extra(p+2*N,2)==0&&relief::extra(p+3*N,2)==6);
    assert(relief::threshold(p,900,50)==0);
    assert(relief::threshold(0,900,50)==24&&relief::threshold(0,100,50)==8);
    assert(relief::threshold(0,900,155)==4);
    for(int i=0;i<M;i++)if(X(i)<2||Y(i)<2||X(i)>=W-2||Y(i)>=H-2)grid[i].stop=-1;
    vector<int> detour;
    for(int i=0;i<=12;i++)detour.push_back(at(35+i,53-i,0));
    for(int x=48;x<=70;x++)detour.push_back(at(x,41,0));
    for(int i=1;i<=12;i++)detour.push_back(at(70+i,41+i,0));
    auto own=detour;
    polish::run(detour,2);polish::run(own,1);
    assert(none_of(detour.begin(),detour.end(),[](int q){return relief::extra(q,2);}));
    assert(own.size()==48);
    stencil[0]={0};
    Net net{};net.name="signal";net.id=2;
    net.pads={{at(40,53,0),false,"A"},{at(80,53,0),false,"B"}};
    nets.push_back(net);
    string old=folder+"/old",out=folder+"/new";
    ofstream(old)<<"fixed 100 40 30 0 50 30 0\nsignal 100 36 50 0 76 50 0\n";
    assert(repairLocal(old.c_str(),out.c_str(),"unknown")==3);
    assert(repairLocal(old.c_str(),out.c_str(),"signal")==0);
    ifstream stream(out);
    string line;
    getline(stream,line);assert(line.find("signal 100 ")==0);
    getline(stream,line);assert(line=="fixed 100 40 30 0 50 30 0");
    assert(grid[at(49,33,0)].used==1);
}
