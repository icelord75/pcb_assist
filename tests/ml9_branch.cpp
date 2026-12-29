#define main grid_main
#include "../native/grid2.cpp"
#undef main
int main(){
    W=H=100; N=W*H; M=4*N;
    dirs={1,W+1,W,W-1,-1,-W-1,-W,1-W};
    grid.resize(M); goal.resize(M); mark.resize(M); pre.resize(M); dist0.resize(M);
    Net n{}; n.id=1;
    vector<int> v;
    for(int x=30;x<=70;x++)v.push_back(at(x,50,0));
    n.paths={v}; n.painted=v;
    n.painted.push_back(v.front()); // implicit singleton
    grid[v[20]].used=1;
    Net locked=n;
    locked.pads.push_back({v[20],true,"A.1"});
    assert(!branch::repair(locked));
    assert(locked.paths==n.paths && locked.painted==n.painted);
    Net joint=n;
    joint.paths.push_back({v[20],v[20]+W});
    assert(!branch::repair(joint));
    assert(branch::repair(n));
    auto &path=n.paths.front();
    assert(path.front()==v.front() && path.back()==v.back());
    assert(count(n.painted.begin(),n.painted.end(),v.front())==2);
    for(size_t i=0;i<path.size();++i){
        assert(!grid[path[i]].used && path[i]/N==0);
        if(i)assert(oct(path[i],path[i-1])<=14);
    }
    stencil[0]={0};paint(n,1);paint(n,-1);
    for(int p:n.painted)assert(!grid[p].used);
}
