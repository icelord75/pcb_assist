// Included after output(). Extra metadata belongs only to the viewer snapshot.
inline int publishFrame(const char* from,const char* to) {
#ifdef _WIN32
    // A viewer may briefly hold the old frame open. Drop only that refresh.
    for (int i=0;i<10;i++) {
        if(MoveFileExA(from,to,MOVEFILE_REPLACE_EXISTING)) return 0;
        if(GetLastError()!=ERROR_SHARING_VIOLATION && GetLastError()!=ERROR_ACCESS_DENIED) return -1;
        Sleep(2);
    }
    return 0;
#else
    return rename(from,to);
#endif
}
struct LiveFrame {
    const char *dest;
    chrono::steady_clock::time_point last=chrono::steady_clock::now();
    vector<array<int,3>> points;
    // Aggregate all hits, including those beyond the point preview cap.
    map<array<int,3>,int> density;
    int routed=0;
    bool refined=false;
    explicit LiveFrame(bool trial):dest(trial?nullptr:getenv("PCB_ASSIST_FRAME")){}
    void begin(){ points.clear(); density.clear(); routed=0; }
    void hit(int p){
        if(!dest)return;
        ++density[{int(floor((X(p)+originX)/20.0)),int(floor((Y(p)+originY)/20.0)),p/N}];
        if(points.size()<3000)
            points.push_back({X(p)+originX,Y(p)+originY,p/N});
    }
    void publish(int pass,int total,const string &net){
        if(!dest)return;
        string tmp=string(dest)+".part";
        output(tmp);
        ofstream file(tmp,ios::app);
        file.exceptions(ios::badbit|ios::failbit);
        file<<"!live frame "<<pass+1<<" "<<routed<<" "<<total<<" "<<net<<"\n";
        for(const auto &pt:points)
            file<<"!live hit "<<pt[0]<<" "<<pt[1]<<" "<<pt[2]<<"\n";
        file.close();
        if(publishFrame(tmp.c_str(),dest)!=0)throw runtime_error("Cannot publish live paths");
        if(total>=0){
            // Preserve the last completed pass during partial routing frames.
            string heat=string(dest)+".heat";
            ofstream cells(tmp);
            cells<<pass+1<<" "<<total<<"\n";
            for(const auto &[q,count]:density)
                cells<<q[0]<<" "<<q[1]<<" "<<q[2]<<" "<<count<<"\n";
            cells.close();
            if(cells)publishFrame(tmp.c_str(),heat.c_str());
        }
        last=chrono::steady_clock::now();
    }
    // After the last pass, while grid2_spokes.h moves tracks off the thermal spokes.
    void refining(int pass,int damaged){
        const bool first=!refined;
        refined=true;routed=damaged;
        if(dest && (first || chrono::steady_clock::now()-last>=chrono::milliseconds(140)))
            publish(pass,-1,"@spokes");
    }
    void progress(int pass,const string &net){
        ++routed;
        if(dest && chrono::steady_clock::now()-last>=chrono::milliseconds(140))
            publish(pass,-1,net);
    }
};
