#pragma once
// Keep every unrelated path byte-for-byte and paint its complete footprint.
int repairLocal(const char* input,const char* dest,const string& selected){
    ifstream src(input);
    if(!src)return 3;
    vector<string> names{selected};
#ifdef GRID2_R4
    if(const char* more=getenv("PCB_REPAIR_GROUP")){
        istringstream inputNames(more);
        string name;
        while(inputNames>>name)names.push_back(name);
    }
#endif
    set<string> missing(names.begin(),names.end());
    if(names.size()!=missing.size()||names.size()>4)return 3;
    vector<Net*> targets;
    for(auto& name:names){
        auto target=find_if(nets.begin(),nets.end(),[&](const Net& n){return n.name==name;});
        if(target==nets.end())return 3;
        targets.push_back(&*target);
    }
    Net fixed{};
    string line;

    vector<string> keep;
    while(getline(src,line)){
        istringstream data(line);
        string name;int w,x,y,l;
        if(!(data>>name>>w)||w!=widthUm)return 3;
        if(find(names.begin(),names.end(),name)!=names.end()){missing.erase(name);continue;}
        keep.push_back(line);
        int prev=-1;
        while(data>>x){
            if(!(data>>y>>l)||!field::anchor(x,y)||(l!=0&&l!=2&&l!=3))return 3;
            int p=at(x,y,l);
            if(prev>=0&&prev/N==l){
                int dx=x-X(prev),dy=y-Y(prev);
                if(l==3||(dx&&dy&&abs(dx)!=abs(dy)))return 3;
                int steps=max(abs(dx),abs(dy));
                for(int k=1;k<steps;k++)
                    fixed.painted.push_back(prev+k*((dx>0)-(dx<0)+W*((dy>0)-(dy<0))));
            }else if(prev>=0&&prev%N!=p%N)return 3;
            fixed.painted.push_back(p);
            prev=p;
        }
        if(!data.eof()||prev<0)return 3;
    }
    if(!missing.empty()||!src.eof())return 3;
    paint(fixed,1);
    penalty=10000;
    for(auto& n:nets)n.paths.clear();
    for(auto target:targets){
#ifdef GRID2_R4
        if(!reachable(*target))return 1;
#endif
        if(!route(*target))return 1;
        for(int p:target->painted)if(grid[p].used)return 1;
        paint(*target,1);
    }
    output(dest);
    ofstream out(dest,ios::app);
    for(auto& row:keep)out<<row<<"\n";
    return out.flush()?0:3;
}
