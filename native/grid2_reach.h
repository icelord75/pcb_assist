#pragma once
// Optimistic graph: ignore congestion, history and spacing between future vias.
// A budget exhaustion means unknown and must fall through to A*.
bool openPad(const Pad& a,int id){
    return ok(grid[a.p],id)||(a.thru&&ok(grid[a.p%N+2*N],id));
}
bool reachable(const Net& n){
    if(n.pads.size()<2)return true;
    unordered_set<int> holes;
    for(auto a:n.pads)if(a.thru)holes.insert(a.p%N);
    vector<int> q;
    // Use the existing search stamps, without changing distances or predecessors.
    ++stamp;
    auto add=[&](int p){
        if(mark[p]!=stamp&&ok(grid[p],n.id)){mark[p]=stamp;q.push_back(p);}
    };
    auto start=n.pads.back();
    add(start.p);
    if(start.thru)add(start.p%N+2*N);
    for(size_t i=0;i<q.size();++i){
        if(i>=2048)return true;
        int p=q[i];
        for(int j=0;j<8;++j)
            if(passable(p,j,n.id))add(p+dirs[j]);
        if(holes.count(p%N)||ok(grid[p%N+3*N],n.id))add(p%N+(2-p/N)*N);
    }
    for(auto a:n.pads)
        if(mark[a.p]!=stamp&&(!a.thru||mark[a.p%N+2*N]!=stamp))return false;
    return true;
}
