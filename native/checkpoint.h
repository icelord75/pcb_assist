// At a pass boundary no search is in flight. Rebuild occupancy from each
// net's painted cells (including duplicates), never from simplified output.
namespace checkpoint {
using Maps = initializer_list<vector<Cell>*>;
inline int restore(mt19937& rng, Maps maps, int limit, int& best, int& stalled, int& left) {
    const char* path=getenv("PCB_LOAD");
    if(!path || trialMode) return 0;
    ifstream in(path);
    auto require=[](bool ok){if(!ok) throw runtime_error("Invalid routing checkpoint");};
    string tag;
    int next=0,w=0,h=0;
    size_t count=0;
    require(bool(in>>tag>>w>>h>>count>>next>>best>>stalled>>left>>rng));
    require(tag=="GRID1" && w==W && h==H && count==nets.size() && next>0 && next<limit);
    unordered_map<int,Net> original;
    for(auto& n:nets) require(original.emplace(n.id,move(n)).second);
    auto cells=[&](vector<int>& v){
        int size=0;
        require(bool(in>>size) && size>=0);
        for(int j=0,p;j<size;j++){
            require(bool(in>>p) && p>=0 && p<M);
            v.push_back(p);
        }
    };
    for(auto& n:nets){
        int id=0, score=0, paths=0;
        require(bool(in>>id>>score>>paths) && original.count(id) && score>=0 && paths>=0);
        n=move(original.at(id));
        original.erase(id);
        n.score=score;
        cells(n.painted);
        for(int j=0;j<paths;j++) cells(n.paths.emplace_back());
        paint(n,1);
    }
    for(auto map:maps){
        for(int i=0,v;;){
            require(bool(in>>i));
            if(i==-1) break;
            require(i>=0 && i<M && bool(in>>v) && v>0);
            (*map)[i].hist=v;
        }
    }
    require(bool(in>>tag) && tag=="END");
    cerr<<"Resuming pass "<<next<<"\n";
    return next;
}

inline bool pause(const mt19937& rng, Maps maps, int next, int best, int stalled, int left){
    const char* gate=getenv("PCB_PAUSE");
    const char* path=getenv("PCB_SAVE");
    if(trialMode || !gate || !path || !ifstream(gate)) return false;
    string tmp=string(path)+".tmp";
    ofstream out(tmp);
    out.exceptions(ios::failbit|ios::badbit);
    out<<"GRID1 "<<W<<" "<<H<<" "<<nets.size()<<" "<<next<<" "<<best<<" "<<stalled<<" "<<left<<"\n"<<rng<<"\n";
    auto cells=[&](const vector<int>& v){
        out<<v.size();
        for(int p:v) out<<" "<<p;
        out<<"\n";
    };
    for(const auto& n:nets){
        out<<n.id<<" "<<n.score<<" "<<n.paths.size()<<"\n";
        cells(n.painted);
        for(const auto& path:n.paths) cells(path);
    }
    for(auto map:maps){
        for(int i=0;i<M;i++) if((*map)[i].hist) out<<i<<" "<<(*map)[i].hist<<"\n";
        out<<"-1\n";
    }
    out<<"END\n";
    out.close();
    filesystem::rename(tmp,path);
    return true;
}
}
