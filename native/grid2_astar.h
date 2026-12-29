#pragma once
namespace fastpath {
struct Stats {
    long long expanded=0, suppressed=0, clipped=0, retries=0;
    ~Stats(){if(getenv("PCB_ASTAR"))cerr<<"@astar "<<expanded<<" "<<suppressed<<" "<<clipped<<" "<<retries<<"\n";}
};
inline Stats stats;
// Child groups are contiguous. Retain capacity across all nets on one board.
struct Heap {
    vector<Step> a;
    bool empty()const{return a.empty();}
    Step top()const{return a.front();}
    void push(Step s){
        size_t i=a.size();
        a.push_back(s);
        while(i){
            size_t parent=(i-1)/4;
            if(!(a[parent]<s))break;
            a[i]=a[parent];i=parent;
        }
        a[i]=s;
    }
    void pop(){
        Step s=a.back();a.pop_back();
        if(empty())return;
        size_t i=0;
        while(4*i+1<a.size()){
            size_t first=4*i+1,best=first;
            for(size_t k=first+1;k<min(first+4,a.size());k++)
                if(a[best]<a[k])best=k;
            if(!(s<a[best]))break;
            a[i]=a[best];i=best;
        }
        a[i]=s;
    }
};
inline bool skip(int oldCost,int candidate){return oldCost-candidate<=24;}
inline bool outside(int h,int g,int nearest){
    return h>nearest+max(600,nearest/3)||1LL*g+h>2LL*nearest+1800;
}
}
