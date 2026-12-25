#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <filesystem>
#include <string>
#include <vector>
namespace fs=std::filesystem;
using std::wstring;

// Exit codes: 2 no KiCad, 3 Python did not start, 4 KiCad is not x64. Otherwise the Python status.
HANDLE journal=INVALID_HANDLE_VALUE;
wstring journalPath;
bool test=false;

wstring env(const wchar_t *name) {
    std::vector<wchar_t> buf(32768);
    DWORD count=GetEnvironmentVariableW(name,buf.data(),buf.size());
    return count && count<buf.size() ? wstring(buf.data()) : L"";
}

// Append access lets a second instance start without overwriting what the first one writes later.
void openJournal() {
    wchar_t folder[MAX_PATH+2];
    DWORD count=GetTempPathW(MAX_PATH+2,folder);
    if(!count||count>MAX_PATH+1)return;
    journalPath=wstring(folder)+L"pcb-assist-start.log";
    SECURITY_ATTRIBUTES inherit{sizeof(inherit),nullptr,TRUE};
    journal=CreateFileW(journalPath.c_str(),FILE_APPEND_DATA|SYNCHRONIZE,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,
                        &inherit,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
}

int fail(int code,wstring text) {
    if(journal!=INVALID_HANDLE_VALUE){
        auto line=text+L"\n";
        std::vector<char> raw(line.size()*4);
        int size=WideCharToMultiByte(CP_UTF8,0,line.data(),int(line.size()),raw.data(),int(raw.size()),nullptr,nullptr);
        DWORD done;
        WriteFile(journal,raw.data(),size,&done,nullptr);
        text+=L"\n\nLog / Журнал:\n"+journalPath;
    }
    if(!test)MessageBoxW(nullptr,text.c_str(),L"PCB Assist",MB_ICONERROR);
    return code;
}

// Machine field of the PE header, 0 when the file cannot be read as a Windows program.
WORD machine(const fs::path &file) {
    HANDLE h=CreateFileW(file.c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,0,nullptr);
    if(h==INVALID_HANDLE_VALUE)return 0;
    IMAGE_DOS_HEADER dos{};
    struct {DWORD signature;WORD machine;} pe{};
    DWORD count=0;
    bool ok=ReadFile(h,&dos,sizeof(dos),&count,nullptr)&&count==sizeof(dos)&&dos.e_magic==IMAGE_DOS_SIGNATURE
        &&SetFilePointer(h,dos.e_lfanew,nullptr,FILE_BEGIN)!=INVALID_SET_FILE_POINTER
        &&ReadFile(h,&pe,sizeof(pe),&count,nullptr)&&count==sizeof(pe)&&pe.signature==IMAGE_NT_SIGNATURE;
    CloseHandle(h);
    return ok?pe.machine:0;
}

int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR args,int) {
    wstring option=args;
    option.erase(option.find_last_not_of(L" \t")+1);
    test=option==L"--check";
    openJournal();
    wchar_t module[32768];
    if(!GetModuleFileNameW(nullptr,module,32768))return 1;
    auto root=fs::path(module).parent_path();
    auto bin=fs::path(env(L"KICAD10_BIN"));
    if(bin.empty())bin=fs::path(env(L"ProgramFiles"))/L"KiCad"/L"10.0"/L"bin";
    auto python=bin/L"python.exe";
    std::error_code error;
    if(!bin.is_absolute()||!fs::exists(python,error)||!fs::exists(bin/L"kicad-cli.exe",error))
        return fail(2,L"Install KiCad 10 x64 or set KICAD10_BIN to its bin directory.\n"
                      L"Установите KiCad 10 x64 или укажите папку bin в KICAD10_BIN.\n\n"+bin.wstring());
    // PCB Assist loads its own x64 libraries into KiCad's Python, so both must match.
    WORD arch=machine(python);
    if(arch&&arch!=IMAGE_FILE_MACHINE_AMD64){
        wstring name=arch==0xAA64?L"ARM64":arch==IMAGE_FILE_MACHINE_I386?L"x86 (32-bit)":L"machine "+std::to_wstring(arch);
        return fail(4,L"This KiCad is built for "+name+L". PCB Assist needs KiCad 10 x64 (x86_64).\n"
                      L"Install it or set KICAD10_BIN to its bin directory.\n\n"
                      L"Этот KiCad собран для "+name+L". Для PCB Assist нужен KiCad 10 x64 (x86_64).\n"
                      L"Установите его или укажите его папку bin в KICAD10_BIN.\n\n"+bin.wstring());
    }
    SetEnvironmentVariableW(L"PYTHONHOME",nullptr);
    SetEnvironmentVariableW(L"PYTHONPATH",nullptr);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE",L"1");
    SetEnvironmentVariableW(L"PYTHONUTF8",L"1");
    SetEnvironmentVariableW(L"QT_PLUGIN_PATH",nullptr);
    SetEnvironmentVariableW(L"QT_FORCE_STDERR_LOGGING",L"1");
    SetEnvironmentVariableW(L"PATH",(bin.wstring()+L";"+env(L"PATH")).c_str());
    if(env(L"KICAD10_3DMODEL_DIR").empty())
        SetEnvironmentVariableW(L"KICAD10_3DMODEL_DIR",(bin.parent_path()/L"share/kicad/3dmodels").c_str());
    auto script=root/L"src"/(test?L"windows_check.py":L"gui.py");
    wstring cmd=L"\""+python.wstring()+L"\" -B -X utf8 \""+script.wstring()+L"\"";
    if(!test)cmd+=wstring(L" ")+args;
    STARTUPINFOW startup{};
    startup.cb=sizeof(startup);
    SECURITY_ATTRIBUTES inherit{sizeof(inherit),nullptr,TRUE};
    HANDLE input=CreateFileW(L"NUL",GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,&inherit,OPEN_EXISTING,0,nullptr);
    bool logged=journal!=INVALID_HANDLE_VALUE&&input!=INVALID_HANDLE_VALUE;
    if(logged){
        startup.dwFlags=STARTF_USESTDHANDLES;
        startup.hStdInput=input;
        startup.hStdOutput=startup.hStdError=journal;
    }
    PROCESS_INFORMATION pi{};
    if(!CreateProcessW(python.c_str(),cmd.data(),nullptr,nullptr,logged,CREATE_NO_WINDOW,
                       nullptr,root.c_str(),&startup,&pi)){
        auto code=std::to_wstring(GetLastError());
        return fail(3,L"Cannot start KiCad's Python, Windows error "+code+L".\n"
                      L"Не удалось запустить Python из KiCad, ошибка Windows "+code+L".\n\n"+python.wstring());
    }
    WaitForSingleObject(pi.hProcess,INFINITE);
    DWORD status=1;
    GetExitCodeProcess(pi.hProcess,&status);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    if(status)return fail(int(status),L"PCB Assist stopped, exit code "+std::to_wstring(status)+L".\n"
                                      L"PCB Assist остановлен, код "+std::to_wstring(status)+L".");
    return 0;
}
