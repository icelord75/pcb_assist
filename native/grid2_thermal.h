#pragma once
// Sidecar coordinates in exported grid ticks, before the internal halo offset.
namespace relief {
inline int weight=0;
inline long long marked=0;
inline int extra(int p,int id){
    int owner=grid[p].thermal;
    if(owner<=-1000)return owner==-1000-id?0:400;  // reserved in grid2_spokes.h
    return owner && owner!=id ? weight : 0;
}
inline int threshold(int p,int nearest,int congestion){
    if(grid[p].thermal)return 0;
    if(congestion>=150)return 4;
    return nearest<700?8:24;
}
bool load(const char* name,bool repair){
    if(!name)return false;
    ifstream f(name);
    if(!f)return false;
    int id,l;
    double x,y,u,v,r;
    weight=repair?120:6;
#if defined(GRID2_RECOVERY) && !defined(GRID2_NORMAL_THERMAL)
    if(!repair)weight=42;
#endif
    while(f>>id){
        if(!(f>>l>>x>>y>>u>>v>>r)||id<=0||(l!=0&&l!=2)||!(r>0&&r<=200)
           ||!isfinite(x+y+u+v)||max({abs(x),abs(y),abs(u),abs(v)})>1e7)return false;
        x-=originX;u-=originX;y-=originY;v-=originY;
        double dx=u-x,dy=v-y,len=dx*dx+dy*dy;
        double reach=r+max(radius,viaRadius)/pitch;
        for(int j=max(0,int(floor(min(y,v)-reach)));j<=min(H-1,int(ceil(max(y,v)+reach)));j++)
            for(int i=max(0,int(floor(min(x,u)-reach)));i<=min(W-1,int(ceil(max(x,u)+reach)));i++){
                double t=len?clamp(((i-x)*dx+(j-y)*dy)/len,0.,1.):0;
                double dist=hypot(i-x-t*dx,j-y-t*dy);
                for(int z:{l,3})if(dist<=r+(z==3?viaRadius:radius)/pitch){
                    auto& owner=grid[at(i,j,z)].thermal;
                    if(!owner)++marked;
                    owner=owner&&owner!=id?-1:id;
                }
            }
    }
    cerr<<"@thermal "<<marked<<"\n";
    return f.eof();
}
}
