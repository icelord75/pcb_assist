#pragma once
// Called with this net removed from the occupancy map. Retain both endpoints
// and all other branches. Fall back to full rip-up on ambiguity or no detour.
namespace branch {
bool repair(Net& n){
    unordered_map<int,int> refs;
    for(int p:n.painted)++refs[p];
    unordered_set<int> anchor;
    for(auto& a:n.pads)anchor.insert(a.p%N);
    for(auto& path:n.paths){
        if(path.empty())return false;
        anchor.insert(path.front()%N);anchor.insert(path.back()%N);
        for(int p:path)if(p/N==3)anchor.insert(p%N);
    }
    auto movable=[&](int p){return p/N!=3 && !anchor.count(p%N) && refs[p]==1;};
    for(auto& path:n.paths){
        for(int i=1;i+1<int(path.size());++i){
            int center=path[i];
            if(!grid[center].used||!movable(center))continue;
            int a=i,b=i;
            while(a>0 && i-a<32 && movable(path[a]) && path[a-1]/N==center/N)--a;
            while(b+1<int(path.size()) && b-i<32 && movable(path[b]) && path[b+1]/N==center/N)++b;
            int start=path[a],finish=path[b];
            if(a==i||b==i||start==finish||grid[start].used||grid[finish].used)return false;
            unordered_set<int> removed(path.begin()+a+1,path.begin()+b);
            int old=0;
            for(int j=a+1;j<=b;++j)old+=oct(path[j-1],path[j]);
            int limit=old+min(240,max(60,old/4));
            ++stamp;
            priority_queue<Step> open;
            auto push=[&](int p,int prev,int d){
                int f=d+oct(p,finish);
                if(f>limit || (mark[p]==stamp && d>=dist0[p]))return;
                mark[p]=stamp;pre[p]=prev;dist0[p]=d;open.push({p,d,f});
            };
            push(start,-1,0);
            int budget=4096;
            while(!open.empty() && budget-->0){
                auto tip=open.top();open.pop();
                int p=tip.p;
                if(tip.g!=dist0[p])continue;
                if(p==finish){
                    vector<int> middle;
                    for(int q=pre[p];q!=start;q=pre[q])middle.push_back(q);
                    reverse(middle.begin(),middle.end());
                    // Unique interior cells only. Keep duplicates and singleton paths elsewhere.
                    n.painted.erase(remove_if(n.painted.begin(),n.painted.end(),
                        [&](int z){return removed.count(z);}),n.painted.end());
                    n.painted.insert(n.painted.end(),middle.begin(),middle.end());
                    path.erase(path.begin()+a+1,path.begin()+b);
                    path.insert(path.begin()+a+1,middle.begin(),middle.end());
                    return true;
                }
                for(int j=0;j<8;j++){
                    int u=p+dirs[j];
                    if(unsigned(u)>=M || u/N!=center/N || grid[u].used || !ok(grid[u],n.id)
                       || !passable(p,j,n.id))continue;
                    if(u!=finish && (anchor.count(u%N)||(refs.count(u)&&!removed.count(u))))continue;
                    if(u!=finish && barrier::extra(u,n.id) && !removed.count(u))continue;
                    int bend=pre[p]>=0 && p-pre[p]!=dirs[j]?6:0;
#ifdef GRID2_RELIEF_POST
                    if(u!=finish && relief::extra(u,n.id) && !removed.count(u))continue;
#endif
                    push(u,p,tip.g+(j%2?14:10)+bend);
                }
            }
            return false;
        }
    }
    return false;
}
}
