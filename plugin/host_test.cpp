// A minimal test host using only the public SDK. No project, no installed plugins.
#define NOMINMAX
#include <windows.h>
#include <windowsx.h>
#include <stdint.h>
#include <cassert>
#include <cstdio>
#include <string>
#include <vector>
#include "plugin2.h"

static HWND client;
static EDIT_HANDLE editor{};
static EDIT_SECTION section{};
static int selected=1,added=0,actions=0;
static bool locked=false,registered=true;
static LPCWSTR effect=L"fade-slide@MotionPack";
static int object;
int main(){
    SetProcessDPIAware();
    auto dll=LoadLibraryW(L"MotionPack.aux2");
    assert(dll);
    auto init=reinterpret_cast<bool(*)(DWORD)>(GetProcAddress(dll,"InitializePlugin"));
    auto load=reinterpret_cast<void(*)(HOST_APP_TABLE*)>(GetProcAddress(dll,"RegisterPlugin"));
    auto close=reinterpret_cast<void(*)()>(GetProcAddress(dll,"UninitializePlugin"));
    assert(init && load && close && init(2012200));
    HOST_APP_TABLE host{};
    host.create_edit_handle=[](){return &editor;};
    host.register_window_client=[](LPCWSTR,HWND h){client=h;};
    editor.enum_effect_name=[](void* data, void(*cb)(void*, LPCWSTR, int,int)){
        cb(data,L"fade-slide@Other",1,1);
        cb(data,L"fade-slide",2,1);
        if(registered)cb(data,effect,EDIT_HANDLE::EFFECT_TYPE_FILTER,EDIT_HANDLE::EFFECT_FLAG_VIDEO);
    };
    editor.call_edit_section_param=[](void* data,void(*cb)(void*,EDIT_SECTION*)){
        ++actions;cb(data,&section);return true;
    };
    section.get_selected_object_num=[](){return selected;};
    section.get_selected_object=[](int idx)->OBJECT_HANDLE{assert(idx==0);return &object;};
    section.get_object_layer_frame=[](OBJECT_HANDLE){return OBJECT_LAYER_FRAME{1,0,100};};
    section.get_layer_lock=[](int layer){assert(layer==1);return locked;};
    section.create_effect=[](OBJECT_HANDLE h,LPCWSTR name)->EFFECT_HANDLE{
        assert(h==&object && wcscmp(name,effect)==0);
        ++added;
        return h;
    };
    load(&host);
    assert(client);
    auto search=GetDlgItem(client,100),combo=GetDlgItem(client,101),apply=GetDlgItem(client,103);
    assert(search && combo && apply && ComboBox_GetCount(combo)==65);
    assert(!IsWindowEnabled(apply));
    int scale=GetDpiForWindow(client);
    auto pick=[&](){
        SendMessage(client,WM_LBUTTONDOWN,0,MAKELPARAM(48*scale/96,122*scale/96));
    };
    auto click=[&](){SendMessage(apply,BM_CLICK,0,0);};
    // Render the window into a private memory DC; no visible app or user project.
    auto dc=CreateCompatibleDC(nullptr);
    BITMAPINFO bi{};
    bi.bmiHeader={sizeof(BITMAPINFOHEADER),520,-520,1,32,BI_RGB};
    void* pixels=nullptr;
    HBITMAP screen=CreateDIBSection(dc,&bi,DIB_RGB_COLORS,&pixels,nullptr,0);
    auto old=SelectObject(dc,screen);
    auto render=[&](){
        SendMessage(client,WM_PRINTCLIENT,WPARAM(dc),PRF_CLIENT);
        for(int i=100;i<=103;i++){
            auto child=GetDlgItem(client,i);
            RECT rect{};GetWindowRect(child,&rect);
            MapWindowPoints(nullptr,client,reinterpret_cast<POINT*>(&rect),2);
            auto state=SaveDC(dc);
            SetViewportOrgEx(dc,rect.left,rect.top,nullptr);
            SendMessage(child,WM_PRINT,WPARAM(dc),PRF_CLIENT|PRF_NONCLIENT|PRF_ERASEBKGND);
            RestoreDC(dc,state);
        }
        GdiFlush();
        auto ptr=static_cast<uint32_t*>(pixels);
        return std::vector<uint32_t>(ptr,ptr+520*520);
    };
    auto original=render();
    pick();
    auto frame=render();
    Sleep(400);
    auto next=render();
    assert(frame!=next);
    assert(added==0 && actions==0);
    FILE* fp=nullptr;
    if(!fopen_s(&fp,"work/plugin-test.bmp","wb")){
        BITMAPFILEHEADER bf{0x4d42,54+520*520*4,0,0,54};
        fwrite(&bf,1,sizeof(bf),fp);
        fwrite(&bi.bmiHeader,1,sizeof(bi.bmiHeader),fp);
        fwrite(pixels,4,520*520,fp);
        fclose(fp);
    }
    SelectObject(dc,old);
    DeleteObject(screen);
    DeleteDC(dc);
    SetWindowText(search,L"no_such_id");
    pick();assert(!IsWindowEnabled(apply));
    SetWindowText(search,L"fade-slide.anm2");
    pick();assert(IsWindowEnabled(apply) && added==0);
    registered=false;click();assert(added==0 && actions==0);
    registered=true;locked=true;click();assert(added==0);
    locked=false;selected=2;click();assert(added==0);
    selected=0;click();assert(added==0);
    selected=1;click();assert(added==1);
    SetWindowText(search,L"たいぷらいたー");
    effect=L"tx-typewriter.anm2";
    pick();click();assert(added==2);
    SetWindowText(search,L"https://motion-reference.takayustudio.jp/#motion=glitch-in");
    effect=L"glitch-in";
    pick();click();assert(added==3);
    SendMessage(GetDlgItem(client,102),BM_CLICK,0,0);
    SendMessage(client,WM_VSCROLL,SB_BOTTOM,0);
    assert(GetScrollPos(client,SB_VERT)>0);
    SendMessage(client,WM_VSCROLL,SB_TOP,0);
    assert(GetScrollPos(client,SB_VERT)==0);
    close();
    assert(!IsWindow(client));
    FreeLibrary(dll);
    puts("MotionPack test host passed: registration, selection, locks, search, effect resolution, scroll, unload");
}
