// Included after output(). Extra metadata belongs only to the viewer snapshot.
struct LiveFrame {
    const char *dest;
    chrono::steady_clock::time_point last=chrono::steady_clock::now();
    vector<array<int,3>> points;
    int routed=0;
    explicit LiveFrame(bool trial):dest(trial?nullptr:getenv("PCB_ASSIST_FRAME")){}
    void begin(){ points.clear(); routed=0; }
    void hit(int p){
        if(dest && points.size()<3000)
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
        if(rename(tmp.c_str(),dest)!=0)throw runtime_error("Cannot publish live paths");
        last=chrono::steady_clock::now();
    }
    void progress(int pass,const string &net){
        ++routed;
        if(dest && chrono::steady_clock::now()-last>=chrono::milliseconds(140))
            publish(pass,-1,net);
    }
};
