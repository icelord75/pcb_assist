#pragma once
// Shorten solved, single-layer runs on the same occupancy grid as A*.
// Every pad, branch and via stays fixed. No routing history penalties here.
namespace polish {
void run(vector<int>& path,int id){
    if(path.size()<4)return;
    vector<int> corners{0};
    for(int i=1;i+1<int(path.size());++i)
        if(path[i]-path[i-1]!=path[i+1]-path[i])corners.push_back(i);
    corners.push_back(path.size()-1);
    vector<int> result{path.front()};
    for(int a=0;a+1<int(corners.size());){
        int next=a+1;
        vector<int> best;
        for(int b=min(a+9,int(corners.size())-1);b>a+1 && best.empty();--b){
            int p=path[corners[a]],q=path[corners[b]];
            int x=X(q)-X(p),y=Y(q)-Y(p);
            int dx=(x>0)-(x<0),dy=(y>0)-(y<0);
            int diagonal=min(abs(x),abs(y)),straight=abs(abs(x)-abs(y));
            if((!straight&&!diagonal)||(straight&&diagonal&&b==a+2))continue;
            int d=dx+W*dy,s=abs(x)>abs(y)?dx:W*dy;
            for(int order=0;order<2;order++){
                int cur=p;
                vector<int> trial;
                for(int i=0;i<diagonal+straight;i++){
                    int step=(order?i>=straight:i<diagonal)?d:s;
                    int dir=find(dirs.begin(),dirs.end(),step)-dirs.begin();
                    if(dir==8||!passable(cur,dir,id))break;
                    cur+=step;
                    if(!ok(grid[cur],id)||grid[cur].used)break;
                    trial.push_back(cur);
                }
                if(cur!=q||trial.empty()||trial.back()!=q)continue;
                auto sharp=[](int u,int v,int w){
                    return (X(v)-X(u))*(X(w)-X(v))+(Y(v)-Y(u))*(Y(w)-Y(v))<=0;
                };
                if(result.size()>1&&sharp(result[result.size()-2],p,trial.front()))continue;
                if(corners[b]+1<int(path.size())&&sharp(trial.size()>1?trial[trial.size()-2]:p,q,path[corners[b]+1]))continue;
                if(room::on||barrier::on){
                    int now=0,then=0;
                    for(int z:trial)now+=room::extra(z,id);
                    for(int k=corners[a]+1;k<=corners[b];k++)then+=room::extra(path[k],id);
                    if(now>then)continue;
                }
#ifdef GRID2_RELIEF_POST
                // A shortcut must not enter a new protected cell.
                bool unsafe=false;
                for(int z:trial)if(relief::extra(z,id)){
                    auto first=path.begin()+corners[a]+1,last=path.begin()+corners[b]+1;
                    if(find(first,last,z)==last){unsafe=true;break;}
                }
                if(unsafe)continue;
#endif
                best=move(trial);
                next=b;
                break;
            }
        }
        if(best.empty())result.insert(result.end(),path.begin()+corners[a]+1,path.begin()+corners[next]+1);
        else result.insert(result.end(),best.begin(),best.end());
        a=next;
    }
    path.swap(result);
}

void finish(){
    for(auto &n:nets){
        paint(n,-1);
        unordered_set<int> anchors;
        for(auto &a:n.pads)anchors.insert(a.p%N);
        for(auto &v:n.paths){
            anchors.insert(v.front()%N);
            anchors.insert(v.back()%N);
            for(int p:v)if(p/N==3)anchors.insert(p%N);
        }
        std::unordered_map<int,int> remaining;
        for(int p:n.painted)++remaining[p];
        for(auto &v:n.paths)for(int p:v)--remaining[p];
        n.painted.clear();
        for(auto kv:remaining)for(int i=0;i<kv.second;i++)n.painted.push_back(kv.first);
        for(auto &v:n.paths){
            vector<int> result;
            for(size_t i=0;i<v.size();){
                size_t j=i;
                while(j+1<v.size()&&v[j+1]/N==v[i]/N){
                    ++j;
                    if(anchors.count(v[j]%N))break;
                }
                vector<int> part(v.begin()+i,v.begin()+j+1);
                if(v[i]/N!=3)run(part,n.id);
                result.insert(result.end(),part.begin(),part.end());
                // A same-layer anchor also starts the next run.
                if(j+1<v.size()&&v[j+1]/N==v[i]/N){
                    result.pop_back();
                    i=j;
                }else i=j+1;
            }
            v.swap(result);
            n.painted.insert(n.painted.end(),v.begin(),v.end());
        }
        paint(n,1);
    }
}
}
