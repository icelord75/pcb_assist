// File-free short negotiation. Full routing logs opt in to the same diagnostics.
static bool trialMode=false,diagnostics=false;
static void conflict(const char* kind,const string& net,int p,int score,const string& pin="-"){
    if(diagnostics)
        cerr<<"@fault "<<kind<<" "<<net<<" "<<X(p)+originX<<" "<<Y(p)+originY
            <<" "<<p/N<<" "<<score<<" "<<pin<<"\n";
}
