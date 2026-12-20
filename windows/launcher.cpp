#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <filesystem>
#include <string>
#include <vector>
namespace fs=std::filesystem;
using std::wstring;

wstring env(const wchar_t *name) {
    std::vector<wchar_t> buf(32768);
    DWORD count=GetEnvironmentVariableW(name,buf.data(),buf.size());
    return count && count<buf.size() ? wstring(buf.data()) : L"";
}

int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR args,int) {
    wchar_t module[32768];
    if(!GetModuleFileNameW(nullptr,module,32768))return 1;
    auto root=fs::path(module).parent_path();
    auto bin=fs::path(env(L"KICAD10_BIN"));
    if(bin.empty())bin=fs::path(env(L"ProgramFiles"))/L"KiCad"/L"10.0"/L"bin";
    auto python=bin/L"python.exe";
    bool test=wstring(args)==L"--check";
    if(!bin.is_absolute()||!fs::exists(python)||!fs::exists(bin/L"kicad-cli.exe")){
        if(!test)MessageBoxW(nullptr,L"Install KiCad 10 x64 or set KICAD10_BIN to its bin directory.\nУстановите KiCad 10 x64 или укажите папку bin в KICAD10_BIN.",L"PCB Assist",MB_ICONERROR);
        return 2;
    }
    SetEnvironmentVariableW(L"PYTHONHOME",nullptr);
    SetEnvironmentVariableW(L"PYTHONPATH",(root/L"packages").c_str());
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE",L"1");
    SetEnvironmentVariableW(L"PYTHONUTF8",L"1");
    SetEnvironmentVariableW(L"QT_PLUGIN_PATH",nullptr);
    SetEnvironmentVariableW(L"PATH",(bin.wstring()+L";"+env(L"PATH")).c_str());
    if(env(L"KICAD10_3DMODEL_DIR").empty())
        SetEnvironmentVariableW(L"KICAD10_3DMODEL_DIR",(bin.parent_path()/L"share/kicad/3dmodels").c_str());
    auto script=root/L"src"/(test?L"windows_check.py":L"gui.py");
    wstring cmd=L"\""+python.wstring()+L"\" -B -X utf8 \""+script.wstring()+L"\"";
    if(!test)cmd+=wstring(L" ")+args;
    STARTUPINFOW startup{};
    startup.cb=sizeof(startup);
    PROCESS_INFORMATION pi{};
    if(!CreateProcessW(python.c_str(),cmd.data(),nullptr,nullptr,FALSE,CREATE_NO_WINDOW,
                       nullptr,root.c_str(),&startup,&pi))return 3;
    WaitForSingleObject(pi.hProcess,INFINITE);
    DWORD status=1;
    GetExitCodeProcess(pi.hProcess,&status);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    if(status&&!test)MessageBoxW(nullptr,L"PCB Assist stopped. Run PCB Assist.exe --check and inspect %TEMP%\\pcb-assist-check.log.",L"PCB Assist",MB_ICONERROR);
    return int(status);
}
