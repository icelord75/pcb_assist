#pragma once
// Candidates are certified against the original KiCad pad in r3_escape.py.
namespace escape_pad {
inline int score(int p,int id){
    if(!ok(grid[p],id))return -1;
    int best=0,total=0;
    for(int j=0;j<8;j++){
        int q=p,length=0;
        for(;length<24;length++){
            int next=q+dirs[j];
            if(X(q)<1||X(q)>=W-1||Y(q)<1||Y(q)>=H-1||
               !passable(q,j,id)||!ok(grid[next],id))break;
            q=next;
        }
        best=max(best,length);
        total+=length;
    }
    return 24*best+total;
}
inline bool choose(const char* file){
    if(!file)return true;
    ifstream in(file);
    if(!in)return false;
    map<tuple<int,string,int,int,int>,Pad*> byPad;
    for(auto &n:nets)for(auto &a:n.pads){
        auto key=make_tuple(n.id,a.ref,X(a.p)+originX,Y(a.p)+originY,a.thru?3:a.p/N);
        if(!byPad.emplace(key,&a).second)byPad[key]=nullptr;
    }
    int id,x,y,l,count,changed=0;
    string ref;
    while(in>>id){
        if(!(in>>ref>>x>>y>>l>>count)||count<1||count>512)return false;
        auto it=byPad.find({id,ref,x,y,l});
        if(it==byPad.end()||!it->second)return false;
        auto &a=*it->second;
        int winner=a.p,top=-1;
        for(int i=0;i<count;i++){
            int u,v;
            if(!(in>>u>>v)||!field::anchor(u,v))return false;
            int p=at(u,v,l%3),s=score(p,id);
            if(l==3){
                int other=score(p+2*N,id);
                if(s<0||other<0)continue;
                s=max(s,other);
            }
            if(s<=0)continue;
            int rank=s*8-min(500,abs(X(p)-X(a.p))+abs(Y(p)-Y(a.p)));
            if(rank>top){top=rank;winner=p;}
        }
        if(winner!=a.p){changed++;a.p=winner;}
        it->second=nullptr;
    }
    cerr<<"@escape "<<changed<<"\n";
    return in.eof();
}
}
