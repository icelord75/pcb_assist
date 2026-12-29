#pragma once
// A step between two clear nodes can pass closer to an obstacle than both of them. A diagonal does so by
// up to 2.5 um at usual clearances, a straight one only next to a point off the grid. The nodes stay
// free, only the step is closed, and only for foreign nets.
namespace steps {
inline vector<unsigned char> closed;       // a bit for every direction, empty without such a step
inline unordered_map<long long,int> owner; // net that may take it, -1 for none
inline bool permitted(int p,int j,int id){
    return closed.empty()||!(closed[p]>>j&1)||owner.at(8LL*p+j)==id;
}
// The end of a segment or the corner of a rectangle, and the distance in ticks that a track has to keep.
inline void around(double x,double y,double reach,int id,int layer){
    const double least=reach*reach,most=least+2;
    for(int j=max(1,int(y-reach)-1);j<=min(H-2,int(y+reach)+1);j++)
    for(int i=max(1,int(x-reach)-1);i<=min(W-2,int(x+reach)+1);i++){
        const double u=i-x,v=j-y,d=u*u+v*v;
        if(d<least||d>=most)continue;
        for(int k=0;k<8;k++){
            const double a=u+sx[k],b=v+sy[k],f=-(u*sx[k]+v*sy[k])/(k%2?2.:1.);
            if(f<=0||f>=1||a*a+b*b<least||hypot(u+f*sx[k],v+f*sy[k])>=reach)continue;
            for(int l:{0,2})if(layer==3||layer==l){
                if(closed.empty())closed.assign(M,0);
                const int p=at(i,j,l);
                closed[p]|=1<<k;
                auto [it,fresh]=owner.emplace(8LL*p+k,id);
                if(!fresh&&it->second!=id)it->second=-1;
            }
        }
    }
}
}
bool passable(int p,int j,int id){return contour::permitted(0,p,j)&&steps::permitted(p,j,id);}
