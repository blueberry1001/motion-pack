// MotionPack Search, Windows x64. Calls the host only on an explicit Add action.
#define NOMINMAX
#include <windows.h>
#include <windowsx.h>
#include <commctrl.h>
#include <shlwapi.h>
#include <gdiplus.h>
#include <stdint.h>
#include <algorithm>
#include <memory>
#include <string>
#include <vector>
#include <map>
#include "plugin2.h"

extern "C" IMAGE_DOS_HEADER __ImageBase;
namespace {
using std::wstring;
using std::max;
using std::min;
const auto instance = reinterpret_cast<HINSTANCE>(&__ImageBase);
constexpr wchar_t classname[] = L"MotionPack.Search.1";
constexpr wchar_t title[] = L"MotionPack";
COMMON_PLUGIN_TABLE info{title,L"MotionPack Search 0.1.0 (preview) / blueberry1001"};
struct Motion {
    LPCWSTR id, name, group, tags, keys;
    int duration, poster;
};
const Motion motions[] = {
#include "entries.inc"
};
constexpr int total = static_cast<int>(std::size(motions));
static_assert(total == 782);
const wchar_t* tabs[] = {L"すべて",L"登場",L"退場",L"ループ",L"文字"};
EDIT_HANDLE* editor{};
HWND window{},search{},groups{},apply{},clearButton{};
HFONT font{},smallFont{};
HBRUSH field{};
ULONG_PTR gdip{};
COLORREF background=RGB(22,22,27), highlight=RGB(194,168,255), muted=RGB(182,179,199);
std::vector<int> results;
std::vector<wstring> keys;
int dpi=96,tab=0,selected=-1,hover=-1,scroll=0,width=0,height=0,cols=1,cell=1,step=1,top=0,bottom=0;
ULONGLONG start=0;
wstring message;
int px(int n){return MulDiv(n,dpi,96);}

wstring normalize(const wstring& value){
    if(value.empty())return {};
    const DWORD flags=LCMAP_LOWERCASE|LCMAP_HIRAGANA|LCMAP_FULLWIDTH;
    const int len=static_cast<int>(value.size());
    int size=LCMapStringEx(L"ja-JP",flags,value.data(),len,nullptr,0,nullptr,nullptr,0);
    if(!size)return value;
    wstring out(size,0);
    LCMapStringEx(L"ja-JP",flags,value.data(),len,out.data(),size,nullptr,nullptr,0);
    return out;
}

struct Sprite{
    IStream* stream{};
    Gdiplus::Bitmap* image{};
    Sprite(int id){
        auto src=FindResource(instance,MAKEINTRESOURCE(id+1000),RT_RCDATA);
        if(!src)return;
        auto data=LockResource(LoadResource(instance,src));
        if(!data)return;
        stream=SHCreateMemStream(static_cast<const BYTE*>(data),SizeofResource(instance,src));
        if(stream)image=Gdiplus::Bitmap::FromStream(stream);
    }
    ~Sprite(){
        delete image;
        if(stream)stream->Release();
    }
};
std::map<int,std::unique_ptr<Sprite>> cache;

void invalidate(){if(window)InvalidateRect(window,nullptr,FALSE);}
int limit(){return max(0,((int(results.size())+cols-1)/cols)*step-max(0,bottom-top));}
void setScroll(int offset){
    scroll=std::clamp(offset,0,limit());
    const int page=max(1,bottom-top);
    SCROLLINFO si{sizeof(si),SIF_RANGE|SIF_PAGE|SIF_POS|SIF_DISABLENOSCROLL,0,
        limit()+page-1,UINT(page),scroll,0};
    SetScrollInfo(window,SB_VERT,&si,TRUE);
    invalidate();
}
void enable(){EnableWindow(apply,selected>=0 && editor);}
void filter(){
    wchar_t buffer[512]{};
    GetWindowText(search,buffer,512);
    wstring text=buffer;
    if(auto p=text.find(L"#motion=");p!=wstring::npos)text.erase(0,p+8);
    if(text.size()>=5 && !_wcsicmp(text.c_str()+text.size()-5,L".anm2"))text.resize(text.size()-5);
    std::vector<wstring> words;
    for(size_t i=0;i<text.size();){
        auto j=text.find_first_of(L" 　",i);
        if(j!=i)words.push_back(normalize(text.substr(i,j-i)));
        if(j==wstring::npos)break;
        i=j+1;
    }
    wchar_t group[128]{};
    if(ComboBox_GetCurSel(groups)>0)GetWindowText(groups,group,128);
    results.clear();
    for(int i=0;i<total;i++){
        if(*group && wcscmp(group,motions[i].group))continue;
        if(tab && !wcsstr(motions[i].tags,tabs[tab]))continue;
        if(std::all_of(words.begin(),words.end(),[i](auto& word){return keys[i].find(word)!=wstring::npos;}))
            results.push_back(i);
    }
    selected=hover=-1;
    message.clear();
    enable();
    setScroll(0);
}

void layout(){
    RECT rect{};
    GetClientRect(window,&rect);
    width=rect.right;height=rect.bottom;
    const int margin=px(9),h=px(29);
    const int split=width<px(280);
    const int editW=max(px(30),width-3*margin-h-(split?0:px(125)));
    MoveWindow(search,margin,margin,editW,h,TRUE);
    MoveWindow(clearButton,margin+editW,margin,h,h,TRUE);
    MoveWindow(groups,split?margin:width-px(125)-margin,split?margin+h+px(6):margin,
        split?max(1,width-2*margin):px(125),px(340),TRUE);
    top=margin+h+px(43)+(split?h+px(6):0);
    bottom=height-px(65);
    MoveWindow(apply,max(0,width-px(89)),bottom+px(12),px(80),px(37),TRUE);
    cols=max(1,(width-2*margin)/px(96));
    cell=max(1,(width-2*margin)/cols);
    step=cell/2+px(cell<px(130)?29:47);
    setScroll(scroll);
}
void setDpi(){
    dpi=max(96,int(GetDpiForWindow(window)));
    HFONT old=font,oldSmall=smallFont;
    auto make=[](int n){
        return CreateFont(-px(n),0,0,0,FW_NORMAL,FALSE,FALSE,FALSE,DEFAULT_CHARSET,
            OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,DEFAULT_PITCH,L"Yu Gothic UI");
    };
    font=make(14);smallFont=make(12);
    for(auto child:{search,groups,apply,clearButton})SendMessage(child,WM_SETFONT,WPARAM(font),TRUE);
    if(old)DeleteObject(old);
    if(oldSmall)DeleteObject(oldSmall);
    layout();
}
void box(HDC dc,RECT r,COLORREF color){
    SetDCBrushColor(dc,color);
    FillRect(dc,&r,static_cast<HBRUSH>(GetStockObject(DC_BRUSH)));
}
void label(HDC dc,RECT rect,LPCWSTR s,COLORREF color,bool center=false,bool tiny=false){
    SetTextColor(dc,color);
    auto old=SelectObject(dc,tiny?smallFont:font);
    DrawTextW(dc,s,-1,&rect,DT_SINGLELINE|DT_VCENTER|DT_NOPREFIX|DT_END_ELLIPSIS|(center?DT_CENTER:DT_LEFT));
    SelectObject(dc,old);
}
RECT tabRect(int i){
    int span=max(0,width-px(18));
    return {px(9)+span*i/5,top-px(35),px(9)+span*(i+1)/5-px(2),top-px(7)};
}
bool PtInRectSimple(RECT rect,POINT pt){return PtInRect(&rect,pt)!=FALSE;}
int hit(int x,int y){
    int col=x-px(9);
    if(col<0||col>=cols*cell||y<top||y>=bottom)return -1;
    int index=((y-top+scroll)/step)*cols+col/cell;
    return index<int(results.size())?results[index]:-1;
}
void paint(HDC screen){
    if(width<=0||height<=0)return;
    auto dc=CreateCompatibleDC(screen);
    auto bmp=CreateCompatibleBitmap(screen,width,height);
    auto old=SelectObject(dc,bmp);
    SetBkMode(dc,TRANSPARENT);
    box(dc,{0,0,width,height},background);
    for(int i=0;i<5;i++){
        auto r=tabRect(i);
        box(dc,r,i==tab?RGB(74,56,109):RGB(39,39,48));
        label(dc,r,tabs[i],i==tab?RGB(255,250,255):muted,true);
    }
    auto saved=SaveDC(dc);
    IntersectClipRect(dc,0,top,width,bottom);
    if(results.empty())label(dc,{0,top,width,top+px(70)},L"該当なし",muted,true);
    const int first=(scroll/step)*cols;
    const int last=min(int(results.size()),((scroll+max(0,bottom-top))/step+1)*cols);
    if(cache.size()>size_t(max(32,2*(last-first))))cache.clear();
    for(int i=first;i<last;i++){
        int id=results[i],x=px(9)+cell*(i%cols),y=top+step*(i/cols)-scroll;
        auto& m=motions[id];
        const bool active=(hover>=0?hover:selected)==id;
        if(selected==id||active)
            box(dc,{x,y,x+cell-px(3),y+step-px(3)},selected==id?RGB(66,47,99):RGB(43,40,54));
        int w=cell-px(11);
        auto& sprite=cache[id];
        if(!sprite)sprite=std::make_unique<Sprite>(id);
        if(sprite->image && w>0){
            int ms=std::clamp(m.duration,850,2600);
            int frame=active?min(19,int((GetTickCount64()-start)%(ms+250))*20/ms):m.poster;
            Gdiplus::Graphics g(dc);
            g.SetInterpolationMode(Gdiplus::InterpolationModeBilinear);
            g.DrawImage(sprite->image,Gdiplus::Rect(x+px(4),y+px(4),w,w/2),
                frame%5*144,frame/5*72,144,72,Gdiplus::UnitPixel);
        }
        int by=y+cell/2;
        label(dc,{x+3,by,x+cell-5,by+px(22)},m.name,RGB(245,244,250),true,cell<px(130));
        if(cell>=px(130))label(dc,{x+3,by+px(21),x+cell-5,by+px(39)},m.id,muted,true,true);
    }
    RestoreDC(dc,saved);
    box(dc,{0,bottom,width,height},RGB(32,31,39));
    const int current=hover>=0?hover:selected;
    wstring caption=std::to_wstring(results.size())+L" 件";
    if(current>=0)caption+=L"  "+wstring(motions[current].name);
    label(dc,{px(10),bottom+px(5),width-px(92),bottom+px(30)},caption.c_str(),highlight);
    wstring status=hover>=0?L"":message;
    if(status.empty())status=current>=0?wstring(motions[current].id)+L".anm2":L"カードを選んでプレビュー";
    label(dc,{px(10),bottom+px(30),width-px(92),height-px(4)},status.c_str(),muted,false,true);
    BitBlt(screen,0,0,width,height,dc,0,0,SRCCOPY);
    SelectObject(dc,old);
    DeleteObject(bmp);
    DeleteDC(dc);
}

struct Request {
    wstring id,registered,result;
    bool packed=false;
};
void resolve(void* ptr,LPCWSTR name,int type,int flags){
    if(!name || type!=EDIT_HANDLE::EFFECT_TYPE_FILTER || !(flags&EDIT_HANDLE::EFFECT_FLAG_VIDEO))return;
    auto& req=*static_cast<Request*>(ptr);
    const wstring& id=req.id;
    wstring n=name;
    if(n==id+L"@MotionPack" || n==id+L"@MotionPack.anm2" ||
       n==id+L".anm2@MotionPack" || n==L"MotionPack\\"+id){
        req.registered=n;
        req.packed=true;
    }else if(!req.packed && (n==id || n==id+L".anm2"))req.registered=n;
}
void addSelected(void* ptr,EDIT_SECTION* section){
    auto& req=*static_cast<Request*>(ptr);
    if(section->get_selected_object_num()!=1){
        req.result=L"素材を1件選択してください";return;
    }
    auto obj=section->get_selected_object(0);
    if(!obj){req.result=L"対象がありません";return;}
    auto range=section->get_object_layer_frame(obj);
    if(section->get_layer_lock(range.layer)){
        req.result=L"ロック中のレイヤーです";return;
    }
    auto effect=section->create_effect(obj,req.registered.c_str());
    req.result=effect?L"追加しました  "+req.id:L"この素材に追加できません";
}
void add(){
    if(!editor || selected<0)return;
    Request req{motions[selected].id,{},{}};
    editor->enum_effect_name(&req,resolve);
    if(req.registered.empty())message=L"対応する .anm2 が未登録です";
    else if(!editor->call_edit_section_param(&req,addSelected))message=L"編集中です。再試行してください";
    else message=req.result;
    invalidate();
}

LRESULT CALLBACK proc(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp){
    if(!window)return DefWindowProcW(hwnd,msg,wp,lp);
    int x=GET_X_LPARAM(lp),y=GET_Y_LPARAM(lp);
    switch(msg){
    case WM_SIZE:layout();return 0;
    case WM_DPICHANGED_AFTERPARENT:setDpi();return 0;
    case WM_ERASEBKGND:return 1;
    case WM_CTLCOLOREDIT:
    case WM_CTLCOLORLISTBOX:
        SetTextColor(HDC(wp),RGB(245,245,250));SetBkColor(HDC(wp),RGB(42,42,52));
        return LRESULT(field);
    case WM_PRINTCLIENT:paint(HDC(wp));return 0;
    case WM_PAINT:{
        PAINTSTRUCT ps{};
        auto dc=BeginPaint(hwnd,&ps);
        paint(dc);
        EndPaint(hwnd,&ps);
        return 0;
    }
    case WM_COMMAND:
        if(HWND(lp)==search && HIWORD(wp)==EN_CHANGE)filter();
        if(HWND(lp)==groups && HIWORD(wp)==CBN_SELCHANGE){tab=0;filter();}
        if(HWND(lp)==apply && HIWORD(wp)==BN_CLICKED)add();
        if(HWND(lp)==clearButton && HIWORD(wp)==BN_CLICKED){
            tab=0;ComboBox_SetCurSel(groups,0);SetWindowText(search,L"");filter();SetFocus(search);
        }
        return 0;
    case WM_LBUTTONDOWN:{
        SetFocus(hwnd);
        POINT pt{x,y};
        for(int i=0;i<5;i++)if(PtInRectSimple(tabRect(i),pt)){
            tab=i;ComboBox_SetCurSel(groups,0);filter();return 0;
        }
        selected=hit(x,y);
        hover=-1;
        start=GetTickCount64();
        message.clear();enable();invalidate();
        return 0;
    }
    case WM_MOUSEMOVE:{
        auto id=hit(x,y);
        if(id!=hover){
            hover=id;
            start=GetTickCount64();
            TRACKMOUSEEVENT event{sizeof(event),TME_LEAVE,hwnd,0};
            TrackMouseEvent(&event);invalidate();
        }
        return 0;
    }
    case WM_MOUSELEAVE:hover=-1;invalidate();return 0;
    case WM_TIMER:
        if(wp==1 && IsWindowVisible(hwnd) && (hover>=0||selected>=0))invalidate();
        return 0;
    case WM_KEYDOWN:{
        if(wp=='F' && GetKeyState(VK_CONTROL)<0){ SetFocus(search);return 0; }
        int change=wp==VK_LEFT?-1:wp==VK_RIGHT?1:wp==VK_UP?-cols:wp==VK_DOWN?cols:0;
        if(!change || results.empty())break;
        auto pos=std::find(results.begin(),results.end(),selected);
        int i=pos==results.end()?0:std::clamp(int(pos-results.begin())+change,0,int(results.size())-1);
        selected=results[i];hover=-1;message.clear();enable();
        start=GetTickCount64();
        int y0=i/cols*step;
        setScroll(y0<scroll?y0:max(scroll,y0+step-(bottom-top)));
        return 0;
    }
    case WM_MOUSEWHEEL:
        hover=-1;setScroll(scroll-GET_WHEEL_DELTA_WPARAM(wp)*step/WHEEL_DELTA);return 0;
    case WM_VSCROLL:{
        SCROLLINFO si{sizeof(si),SIF_TRACKPOS};
        GetScrollInfo(hwnd,SB_VERT,&si);
        int pos=scroll;
        switch(LOWORD(wp)){
        case SB_LINEUP:pos-=step;break;
        case SB_LINEDOWN:pos+=step;break;
        case SB_PAGEUP:pos-=bottom-top;break;
        case SB_PAGEDOWN:pos+=bottom-top;break;
        case SB_THUMBTRACK:case SB_THUMBPOSITION:pos=si.nTrackPos;break;
        case SB_TOP:pos=0;break;
        case SB_BOTTOM:pos=limit();break;
        }
        hover=-1;setScroll(pos);return 0;
    }
    case WM_DESTROY:
        KillTimer(hwnd,1);
        window=nullptr;
        break;
    }
    return DefWindowProcW(hwnd,msg,wp,lp);
}
}
#define API extern "C" __declspec(dllexport)
API DWORD RequiredVersion(){return 2012200;}
API COMMON_PLUGIN_TABLE* GetCommonPluginTable(){return &info;}
API bool InitializePlugin(DWORD){
    Gdiplus::GdiplusStartupInput init;
    return Gdiplus::GdiplusStartup(&gdip,&init,nullptr)==Gdiplus::Ok;
}
API void RegisterPlugin(HOST_APP_TABLE* host){
    WNDCLASSEX wc{};
    wc.cbSize=sizeof(wc);
    wc.lpfnWndProc=proc;
    wc.hInstance=instance;
    wc.hCursor=LoadCursor(nullptr,IDC_ARROW);
    wc.lpszClassName=classname;
    if(!RegisterClassEx(&wc))return;
    field=CreateSolidBrush(RGB(42,42,52));
    window=CreateWindowEx(0,classname,title,WS_POPUP|WS_CLIPCHILDREN|WS_VSCROLL,
        0,0,520,520,nullptr,nullptr,instance,nullptr);
    if(!window)return;
    auto child=[](LPCWSTR cls,LPCWSTR text,DWORD styles,INT_PTR id){
        return CreateWindowEx(0,cls,text,WS_VISIBLE|WS_CHILD|WS_TABSTOP|styles,0,0,1,1,
            window,HMENU(id),instance,nullptr);
    };
    search=child(WC_EDIT,L"",ES_AUTOHSCROLL|WS_BORDER,100);
    groups=child(WC_COMBOBOX,L"",CBS_DROPDOWNLIST|WS_VSCROLL,101);
    clearButton=child(WC_BUTTON,L"×",0,102);
    apply=child(WC_BUTTON,L"追加",0,103);
    SendMessage(search,EM_SETCUEBANNER,TRUE,LPARAM(L"名前・効果・ファイル名"));
    SendMessage(search,EM_SETLIMITTEXT,500,0);
    ComboBox_AddString(groups,L"全カテゴリ");
    for(auto& m:motions){
        keys.push_back(normalize(m.keys));
        if(ComboBox_FindStringExact(groups,-1,m.group)==CB_ERR)ComboBox_AddString(groups,m.group);
    }
    ComboBox_SetCurSel(groups,0);
    editor=host->create_edit_handle();
    setDpi();
    filter();
    host->register_window_client(title,window);
    SetTimer(window,1,65,nullptr);
}
API void UninitializePlugin(){
    if(window)DestroyWindow(window);
    UnregisterClass(classname,instance);
    cache.clear();
    if(font)DeleteObject(font);
    if(smallFont)DeleteObject(smallFont);
    if(field)DeleteObject(field);
    if(gdip)Gdiplus::GdiplusShutdown(gdip);
}
