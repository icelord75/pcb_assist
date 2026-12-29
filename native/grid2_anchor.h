#pragma once
// Other nodes of a pad for a track to end on. Only an input with exact pads has them.
namespace anchor {
struct Spots { vector<int> nodes; bool crossed=false; };
map<pair<size_t,size_t>,Spots> spots; // By net and pad, in the order of the input.

// alt COUNT x y ... belongs to the pad before it, crossed marks one that touches copper of another net.
inline bool read(istream& in,const string& cmd){
    if(nets.empty()||nets.back().pads.empty())return false;
    auto& s=spots[{nets.size()-1,nets.back().pads.size()-1}];
    if(cmd=="crossed")return s.crossed=true;
    int count;
    if(!(in>>count)||count<1||count>100000)return false;
    while(count--){
        int i,j;
        if(!(in>>i>>j)||!field::anchor(i,j))return false;
        s.nodes.push_back(at(i,j,0));
    }
    return true;
}
map<int,vector<set<int>>> pockets; // By net, areas that a track cannot leave.
// Whether a track gets further away than a pocket between the pads.
inline bool leaves(int start,int id){
    constexpr size_t enough=2000;
    auto& closed=pockets[id];
    for(const auto& area:closed)if(area.count(start))return false;
    vector<int> todo{start};
    set<int> seen{start};
    while(!todo.empty()){
        int p=todo.back();todo.pop_back();
        if(seen.size()>enough)return true;
        const int via=p%N+3*N,other=p%N+(2-p/N)*N;
        if(ok(grid[via],id)&&ok(grid[other],id))return true;
        for(int j=0;j<8;j++){
            const int q=p+dirs[j];
            if(ok(grid[q],id)&&passable(p,j,id)&&seen.insert(q).second)todo.push_back(q);
        }
    }
    closed.push_back(move(seen));
    return false;
}
// Moves an anchor that is taken or stands in a pocket. A pad on another net's copper may have no way out: with skip it
// is left out, so that the rest of the board gets its tracks.
inline void choose(bool skip){
    if(spots.empty())return;
    vector<Net> kept;
    for(size_t n=0;n<nets.size();n++){
        Net net=nets[n];
        net.pads.clear();
        for(size_t k=0;k<nets[n].pads.size();k++){
            Pad pad=nets[n].pads[k];
            const Spots& s=spots[{n,k}];
            const vector<int> layers=pad.thru?vector<int>{0,2}:vector<int>{pad.p/N};
            vector<int> nodes{pad.p%N};
            nodes.insert(nodes.end(),s.nodes.begin(),s.nodes.end());
            stable_sort(nodes.begin()+1,nodes.end(),[&](int a,int b){
                return hypot(X(a)-X(pad.p),Y(a)-Y(pad.p))<hypot(X(b)-X(pad.p),Y(b)-Y(pad.p));
            });
            // Best is a node that leaves the pad, on both layers of a hole, then the nearest one.
            int best=-1,rank=0;
            for(int p:nodes){
                int free=0,out=0;
                for(int l:layers)if(ok(grid[p+l*N],net.id)){free++;out+=leaves(p+l*N,net.id);}
                const int value=free?1+(out?4:0)+free:0;
                if(value>rank){rank=value;best=p;}
                if(out&&free==int(layers.size()))break;
            }
            // A track can still join it to another pad of the net in the same pocket.
            const auto within=[&](size_t other,const set<int>& area){
                const Pad& a=nets[n].pads[other];
                vector<int> all=spots[{n,other}].nodes;
                all.push_back(a.p%N);
                return any_of(all.begin(),all.end(),[&](int p){
                    return a.thru?area.count(p)||area.count(p+2*N):area.count(p+a.p/N*N);
                });
            };
            bool alone=true;
            if(skip&&s.crossed&&best>=0&&rank<4)for(const auto& area:pockets[net.id])if(within(k,area))
                for(size_t other=0;other<nets[n].pads.size();other++)if(other!=k&&within(other,area))alone=false;
            if(best<0||(skip&&s.crossed&&rank<4&&alone)){
                if(!s.crossed||!skip){net.pads.push_back(pad);continue;}
                cerr<<"@skipped "<<net.name<<" "<<pad.ref<<" "<<X(pad.p)+originX<<" "<<Y(pad.p)+originY<<" "<<pad.p/N<<"\n";
                continue;
            }
            if(best!=pad.p%N)cerr<<"@anchor "<<net.name<<" "<<pad.ref<<" "<<X(best)+originX<<" "<<Y(best)+originY<<"\n";
            vector<int> open;
            for(int l:layers)if(ok(grid[best+l*N],net.id))open.push_back(l);
            pad.p=best+open[0]*N;
            pad.thru=pad.thru&&open.size()==2;
            net.pads.push_back(pad);
        }
        if(net.pads.size()>1)kept.push_back(net);
    }
    nets=kept;
}
}
