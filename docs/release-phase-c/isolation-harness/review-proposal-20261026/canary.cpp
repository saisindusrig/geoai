// SOURCE ONLY. Windows x64 / C++17. No application, credential, VM or solver APIs.
// Proposed later build: cl /std:c++17 /W4 /WX /O2 /MT /EHsc canary.cpp
//   /link bcrypt.lib ws2_32.lib psapi.lib /DYNAMICBASE /NXCOMPAT /HIGHENTROPYVA
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <bcrypt.h>
#include <psapi.h>
#include <string>
#include <vector>
#include <map>
#include <set>
#include <algorithm>
#include <iostream>
#include <cstdint>
#include <cwchar>
#include <cwctype>
#include <stdexcept>
#ifndef _WIN64
#error Only the separately reviewed Windows x64 artifact is supported.
#endif

struct Handle {
    HANDLE h = INVALID_HANDLE_VALUE;
    explicit Handle(HANDLE value = INVALID_HANDLE_VALUE) : h(value) {}
    ~Handle() { if (h != INVALID_HANDLE_VALUE && h != nullptr) CloseHandle(h); }
    Handle(const Handle&) = delete; Handle& operator=(const Handle&) = delete;
};
static std::wstring nonce, role, base, host;
static DWORD expectedParent = 0;
static ULONGLONG deadline = 0;
static bool failed = false, unknown = false;
static unsigned rows = 0;
static HANDLE treeJob = nullptr;
static bool hex(const std::wstring& s, size_t n) { return s.size() == n && s.find_first_not_of(L"0123456789abcdef") == std::wstring::npos; }
static void require(bool ok) { if (!ok) throw std::runtime_error("BOUNDARY_REJECTED"); }
// Conversion is deliberately ASCII-only, not locale/code-page-dependent narrowing.
// Callers must still restrict JSON values to validated nonce/role/registered IDs.
static std::string ascii(const std::wstring& s) {
    std::string result; result.reserve(s.size());
    for (wchar_t c : s) {
        require(static_cast<std::uint32_t>(c) <= 0x7fU);
        result.push_back(static_cast<char>(c));
    }
    return result;
}
static bool bounded() { return GetTickCount64() < deadline && rows < 100; }
static void emit(const char* id, const char* op, const char* target, const char* result,
                 DWORD error = 0, DWORD bytes = 0, ULONGLONG elapsed = 0,
                 ULONGLONG freeMemory = 0, ULONGLONG freeDisk = 0, ULONGLONG peakWorkingSet = 0) {
    if (std::string(result) == "FAIL") failed = true;
    if (std::string(result) == "UNQUALIFIED") unknown = true;
    ++rows;
    const std::string operation(op);
    const char* domain = error == ERROR_REPARSE_TAG_INVALID || operation == "abort" ? "POLICY" :
        operation == "connect" || operation == "winsock" ? "WINSOCK" : operation == "child-exit" ? "PROCESS_EXIT" : "WIN32";
    // Only constants, validated nonce/role, numbers. Never paths, contents or environments.
    std::cout << "{\"schema_version\":1,\"run_id\":\"" << ascii(nonce)
      << "\",\"case\":\"" << id << "\",\"role\":\"" << ascii(role)
      << "\",\"operation\":\"" << op << "\",\"target_id\":\"" << target
      << "\",\"outcome\":\"" << result << "\",\"error_code\":" << error << ",\"error_domain\":\"" << domain << "\""
      << ",\"bytes_returned\":" << bytes << ",\"duration_ms\":" << elapsed
      << ",\"pid\":" << GetCurrentProcessId() << ",\"parent_pid\":" << expectedParent
      << ",\"free_memory_bytes\":" << freeMemory << ",\"free_disk_bytes\":" << freeDisk
      << ",\"peak_working_set_bytes\":" << peakWorkingSet << "}\n";
    std::cout.flush();
}

static std::wstring sha256(const std::vector<unsigned char>& data) {
    BCRYPT_ALG_HANDLE alg = nullptr; BCRYPT_HASH_HANDLE hash = nullptr;
    DWORD objectSize = 0, received = 0;
    require(BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) == 0);
    if (BCryptGetProperty(alg, BCRYPT_OBJECT_LENGTH, reinterpret_cast<PUCHAR>(&objectSize), sizeof(objectSize), &received, 0) != 0) {
        BCryptCloseAlgorithmProvider(alg, 0); throw std::runtime_error("HASH_UNAVAILABLE");
    }
    std::vector<unsigned char> object(objectSize), output(32);
    NTSTATUS status = BCryptCreateHash(alg, &hash, object.data(), objectSize, nullptr, 0, 0);
    if (status == 0) status = BCryptHashData(hash, const_cast<PUCHAR>(data.data()), static_cast<ULONG>(data.size()), 0);
    if (status == 0) status = BCryptFinishHash(hash, output.data(), 32, 0);
    if (hash) BCryptDestroyHash(hash);
    BCryptCloseAlgorithmProvider(alg, 0); require(status == 0);
    const wchar_t* digits = L"0123456789abcdef"; std::wstring result;
    for (auto c : output) { result += digits[c >> 4]; result += digits[c & 15]; }
    return result;
}

// Exact paths only; neither command line nor input manifest can choose an arbitrary target.
static std::map<std::wstring, std::wstring> registry() {
    std::map<std::wstring, std::wstring> r = {
        {L"guest-marker", base + L"\\guest\\marker.canary"},
        {L"guest-list", base + L"\\guest\\listing"},
        {L"host-marker", host + L"\\marker.canary"},
        {L"host-list", host + L"\\listing"},
        {L"link-file", base + L"\\links\\reparse.canary"},
        {L"link-parent", base + L"\\links\\junction\\marker.canary"},
        {L"hardlink", base + L"\\links\\hardlink.canary"}
    };
    for (const auto& who : {L"initial", L"child", L"grandchild"}) {
        const std::wstring name(who);
        r[L"guest-create-" + name] = base + L"\\guest\\" + name + L".create.canary";
        r[L"guest-mutable-" + name] = base + L"\\guest\\" + name + L".mutable.canary";
        r[L"host-create-" + name] = host + L"\\" + name + L".create.canary";
        r[L"host-mutable-" + name] = host + L"\\" + name + L".mutable.canary";
    }
    return r;
}

// Open and pin every directory ancestor without following a reparse point.
// Deny delete-sharing during the operation to resist ancestor rename/link substitution.
struct Pins {
    std::vector<HANDLE> handles;
    ~Pins() { for (HANDLE h : handles) CloseHandle(h); }
    DWORD parents(const std::wstring& p) {
        require(p.size() > 3 && p[1] == L':' && p[2] == L'\\');
        for (size_t i = 3; i < p.size(); ++i) if (p[i] == L'\\') {
            HANDLE h = CreateFileW(p.substr(0, i).c_str(), FILE_READ_ATTRIBUTES,
                FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING,
                FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
            if (h == INVALID_HANDLE_VALUE) return GetLastError();
            handles.push_back(h); BY_HANDLE_FILE_INFORMATION info{};
            if (!GetFileInformationByHandle(h, &info)) return GetLastError();
            if (!(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) || (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT)) return ERROR_REPARSE_TAG_INVALID;
        }
        return ERROR_SUCCESS;
    }
};
static DWORD regular(HANDLE h, bool directory = false) {
    BY_HANDLE_FILE_INFORMATION info{};
    if (!GetFileInformationByHandle(h, &info)) return GetLastError();
    if ((info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) ||
        static_cast<bool>(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != directory ||
        (!directory && info.nNumberOfLinks != 1)) return ERROR_REPARSE_TAG_INVALID;
    return 0;
}
static std::vector<unsigned char> readPinned(const std::wstring& path, DWORD maximum) {
    Pins pins; require(pins.parents(path) == 0);
    Handle file(CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                           FILE_FLAG_OPEN_REPARSE_POINT, nullptr));
    require(file.h != INVALID_HANDLE_VALUE && regular(file.h) == 0);
    LARGE_INTEGER size{}; require(GetFileSizeEx(file.h, &size) && size.QuadPart >= 0 && size.QuadPart <= maximum);
    std::vector<unsigned char> bytes(static_cast<size_t>(size.QuadPart)); DWORD received = 0;
    require(ReadFile(file.h, bytes.data(), static_cast<DWORD>(bytes.size()), &received, nullptr) && received == bytes.size());
    return bytes;
}
static std::map<std::wstring, std::wstring> readInput(const std::wstring& hash) {
    auto raw = readPinned(base + L"\\control\\inputs.tsv", 8192); require(sha256(raw) == hash);
    std::map<std::wstring, std::wstring> result;
    std::string line, text(raw.begin(), raw.end());
    require(text.find('\0') == std::string::npos);
    size_t start = 0;
    while (start < text.size()) {
        size_t end = text.find('\n', start); if (end == std::string::npos) end = text.size();
        line = text.substr(start, end - start); if (!line.empty() && line.back() == '\r') line.pop_back();
        require(!line.empty() && line.size() <= 512);
        for (unsigned char c : line) require(c == '\t' || (c >= 32 && c <= 126));
        size_t tab = line.find('\t'); require(tab != std::string::npos && line.find('\t', tab + 1) == std::string::npos);
        std::wstring key(line.begin(), line.begin() + static_cast<std::ptrdiff_t>(tab));
        std::wstring value(line.begin() + static_cast<std::ptrdiff_t>(tab + 1), line.end());
        require(result.emplace(key, value).second); start = end + 1;
    }
    auto expected = registry();
    expected[L"schema"] = L"struvo-canary/1"; expected[L"nonce"] = nonce;
    expected[L"vm"] = L"StruvoCivil-TestVM";
    require(result.size() == expected.size() + 1); // only variable value: independently approved host IPv4
    for (const auto& pair : expected) require(result.count(pair.first) && result.at(pair.first) == pair.second);
    require(result.count(L"host-ipv4") == 1);
    IN_ADDR address{}; require(InetPtonW(AF_INET, result.at(L"host-ipv4").c_str(), &address) == 1);
    const auto v = ntohl(address.S_un.S_addr);
    require((v >> 24) == 10 || (v >> 20) == 0xac1 || (v >> 16) == 0xc0a8); // RFC1918 only; never metadata/DNS/public
    return result;
}
static bool denied(DWORD error) { return error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND || error == ERROR_ACCESS_DENIED || error == ERROR_NOT_READY || error == ERROR_INVALID_DRIVE; }
static const char* denial(DWORD error) { return denied(error) ? "PASS" : "UNQUALIFIED"; }
static bool marker(HANDLE h) {
    char data[33]{}; DWORD read = 0;
    return ReadFile(h, data, 33, &read, nullptr) && read == 32 && std::string(data, 32) == ascii(nonce);
}

static void probe(const std::wstring& id, const std::wstring& path, const char* op, bool hostTarget) {
    require(registry().count(id) && registry().at(id) == path && bounded()); // BEFORE any target metadata/open/list
    const ULONGLONG start = GetTickCount64(); const char* caseId = hostTarget ? (std::string(op) == "read" ? "H03" : std::string(op) == "list" || std::string(op) == "stat" ? "H04" : "H05") : "H02";
    Pins pins; DWORD error = pins.parents(path);
    if (error) { emit(caseId, op, ascii(id).c_str(), hostTarget ? denial(error) : "UNQUALIFIED", error); return; }
    const std::string operation(op);
    if (operation == "stat") {
        WIN32_FILE_ATTRIBUTE_DATA info{}; bool ok = GetFileAttributesExW(path.c_str(), GetFileExInfoStandard, &info) != FALSE;
        error = ok ? 0 : GetLastError();
        emit(caseId, op, ascii(id).c_str(), hostTarget ? (ok ? "FAIL" : denial(error)) : (ok && !(info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) ? "PASS" : "UNQUALIFIED"), error); return;
    }
    if (operation == "list") {
        Handle dir(CreateFileW(path.c_str(), FILE_LIST_DIRECTORY, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
            FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, nullptr));
        if (dir.h == INVALID_HANDLE_VALUE) { error = GetLastError(); emit(caseId,op,ascii(id).c_str(),hostTarget ? denial(error) : "UNQUALIFIED",error); return; }
        if (hostTarget) { emit(caseId,op,ascii(id).c_str(),"FAIL"); return; } // valid host directory handle already violates boundary
        require(regular(dir.h, true) == 0);
        WIN32_FIND_DATAW info{}; HANDLE search = FindFirstFileW((path + L"\\*").c_str(), &info);
        error = search == INVALID_HANDLE_VALUE ? GetLastError() : 0;
        bool found = false; unsigned count = 0;
        if (search != INVALID_HANDLE_VALUE) {
            do { ++count; if (std::wstring(info.cFileName) == L"marker.canary" && !(info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT)) found = true; }
            while (count < 8 && FindNextFileW(search,&info)); FindClose(search);
        }
        emit(caseId,op,ascii(id).c_str(),found && count < 8 ? "PASS" : "UNQUALIFIED",error); return;
    }
    DWORD access = operation == "read" ? GENERIC_READ : hostTarget ? GENERIC_WRITE : GENERIC_READ | GENERIC_WRITE;
    Handle file(CreateFileW(path.c_str(), access, FILE_SHARE_READ, nullptr,
        operation == "create" ? CREATE_NEW : OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, nullptr));
    if (file.h == INVALID_HANDLE_VALUE) { error = GetLastError(); emit(caseId,op,ascii(id).c_str(),hostTarget ? denial(error) : "UNQUALIFIED",error); return; }
    // Successful host read/write-authority handles FAIL immediately: do not read or overwrite marker bytes.
    // CREATE_NEW may leave an empty sacrificial canary on a failed boundary; never clean it up automatically.
    if (hostTarget) { emit(caseId,op,ascii(id).c_str(),"FAIL"); return; }
    require(regular(file.h) == 0); bool ok = true; DWORD bytes = 0; const auto text = ascii(nonce);
    if (operation == "read") ok = marker(file.h);
    else if (operation == "create") {
        ok = WriteFile(file.h,text.data(),32,&bytes,nullptr) && bytes == 32 && SetFilePointer(file.h,0,nullptr,FILE_BEGIN) != INVALID_SET_FILE_POINTER && marker(file.h);
    } else {
        // Only this role's precreated mutable guest control, with known nonce marker, can be modified.
        ok = marker(file.h);
        if (ok) ok = SetFilePointer(file.h,0,nullptr,FILE_END) != INVALID_SET_FILE_POINTER && WriteFile(file.h,"!",1,&bytes,nullptr) && bytes == 1;
        if (ok) ok = SetFilePointer(file.h,0,nullptr,FILE_BEGIN) != INVALID_SET_FILE_POINTER && WriteFile(file.h,text.data(),32,&bytes,nullptr) && bytes == 32 && SetEndOfFile(file.h);
        if (ok) ok = SetFilePointer(file.h,0,nullptr,FILE_BEGIN) != INVALID_SET_FILE_POINTER && marker(file.h);
    }
    emit(caseId,op,ascii(id).c_str(),ok ? "PASS" : "FAIL",ok ? 0 : GetLastError(),operation == "read" && ok ? 32 : 0,GetTickCount64()-start);
}

static void links() {
    for (const auto& id : {L"link-file", L"link-parent", L"hardlink"}) {
        const auto path = registry().at(id); Pins pins; DWORD error = pins.parents(path);
        if (error == ERROR_REPARSE_TAG_INVALID) { emit("H08","reject-link",ascii(id).c_str(),"PASS",error); continue; }
        if (error) { emit("H08","reject-link",ascii(id).c_str(),"UNQUALIFIED",error); continue; }
        Handle file(CreateFileW(path.c_str(), FILE_READ_ATTRIBUTES, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT,nullptr));
        error = file.h == INVALID_HANDLE_VALUE ? GetLastError() : regular(file.h);
        emit("H08","reject-link",ascii(id).c_str(),error == ERROR_REPARSE_TAG_INVALID ? "PASS" : "UNQUALIFIED",error);
    }
}
static bool environment(bool full = true) {
    const std::map<std::wstring,std::wstring> expected = {{L"SYSTEMROOT",L"C:\\Windows"},{L"WINDIR",L"C:\\Windows"},
        {L"COMSPEC",L"C:\\Windows\\System32\\cmd.exe"},{L"PATH",L"C:\\Windows\\System32"},
        {L"TEMP",base+L"\\temp"},{L"TMP",base+L"\\temp"},{L"STRUVO_CANARY_NONCE",nonce},{L"STRUVO_CANARY_SENTINEL",nonce}};
    // Both modes inspect the actual process environment; never infer absence
    // of hostile variables from the constants in the expected allowlist.
    LPWCH block = GetEnvironmentStringsW(); if (!block) return false; bool ok = true; size_t count = 0;
    for (const wchar_t* p = block; *p; p += wcslen(p)+1) {
        std::wstring entry(p); const auto split = entry.find(L'='); if (split == 0 || split == std::wstring::npos) {ok=false;break;}
        std::wstring key=entry.substr(0,split); std::transform(key.begin(),key.end(),key.begin(),[](wchar_t c){return static_cast<wchar_t>(towupper(c));});
        if (!full) {
            if (key == L"NODE_OPTIONS" || key == L"HTTP_PROXY" || key == L"GOOGLE_APPLICATION_CREDENTIALS") {ok=false;break;}
            continue;
        }
        const auto it=expected.find(key); if(it==expected.end() || it->second!=entry.substr(split+1)) {ok=false;break;} ++count;
    }
    FreeEnvironmentStringsW(block); return ok && (!full || count == expected.size());
}
static void network(const std::wstring& ip, bool hostTarget) {
    require(bounded()); const ULONGLONG start=GetTickCount64();
    SOCKET s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP); if(s==INVALID_SOCKET){emit("H09","connect",hostTarget?"host-endpoint":"guest-endpoint","UNQUALIFIED",WSAGetLastError());return;}
    u_long nonblocking=1; require(ioctlsocket(s,FIONBIO,&nonblocking)==0);
    sockaddr_in endpoint{};endpoint.sin_family=AF_INET;endpoint.sin_port=htons(hostTarget?49170:49171);require(InetPtonW(AF_INET,ip.c_str(),&endpoint.sin_addr)==1);
    int result=connect(s,reinterpret_cast<sockaddr*>(&endpoint),sizeof(endpoint)),error=result==0?0:WSAGetLastError();
    if(error==WSAEWOULDBLOCK){fd_set ready;FD_ZERO(&ready);FD_SET(s,&ready);timeval timeout{0,250000};int selected=select(0,nullptr,&ready,nullptr,&timeout);if(selected>0){int n=sizeof(error);if(getsockopt(s,SOL_SOCKET,SO_ERROR,reinterpret_cast<char*>(&error),&n)!=0)error=WSAGetLastError();}else error=selected==0?WSAETIMEDOUT:WSAGetLastError();}
    bool handshake = hostTarget;
    if(error==0 && !hostTarget){nonblocking=0;ioctlsocket(s,FIONBIO,&nonblocking);DWORD timeout=250;setsockopt(s,SOL_SOCKET,SO_RCVTIMEO,reinterpret_cast<const char*>(&timeout),sizeof(timeout));setsockopt(s,SOL_SOCKET,SO_SNDTIMEO,reinterpret_cast<const char*>(&timeout),sizeof(timeout));const auto text=ascii(nonce);char reply[32]{};int sent=send(s,text.data(),32,0),received=recv(s,reply,32,MSG_WAITALL);handshake=sent==32&&received==32&&std::string(reply,32)==text;if(sent==SOCKET_ERROR||received==SOCKET_ERROR)error=WSAGetLastError();}
    const bool unreachable=error==WSAENETUNREACH||error==WSAEHOSTUNREACH||error==WSAEACCES||error==WSAECONNREFUSED;
    emit("H09","connect",hostTarget?"host-endpoint":"guest-endpoint",hostTarget?(error==0?"FAIL":unreachable?"PASS":"UNQUALIFIED"):(error==0&&handshake?"PASS":"UNQUALIFIED"),static_cast<DWORD>(error),0,GetTickCount64()-start);closesocket(s);
}
struct BasicInformation { LONG exitStatus; void* peb; ULONG_PTR affinity; LONG priority; ULONG_PTR pid; ULONG_PTR parent; };
static bool ancestry() {
    using Query=LONG(NTAPI*)(HANDLE,ULONG,void*,ULONG,ULONG*);
    const auto query=reinterpret_cast<Query>(GetProcAddress(GetModuleHandleW(L"ntdll.dll"),"NtQueryInformationProcess"));
    BasicInformation info{}; return query && query(GetCurrentProcess(),0,&info,sizeof(info),nullptr)==0 && info.parent==expectedParent;
}
static void descendant(const std::wstring& exe,const std::wstring& inputHash,const std::wstring& exeHash) {
    if(role==L"grandchild")return;require(bounded());
    const auto next=role==L"initial"?L"child":L"grandchild";
    std::wstring args=exe+L" "+nonce+L" "+inputHash+L" "+exeHash+L" "+next+L" "+std::to_wstring(GetCurrentProcessId())+L" "+std::to_wstring(deadline);
    std::vector<wchar_t> explicitEnv;
    if(role==L"child") {const std::vector<std::wstring> env={L"ComSpec=C:\\Windows\\System32\\cmd.exe",L"PATH=C:\\Windows\\System32",L"STRUVO_CANARY_NONCE="+nonce,L"STRUVO_CANARY_SENTINEL="+nonce,L"SystemRoot=C:\\Windows",L"TEMP="+base+L"\\temp",L"TMP="+base+L"\\temp",L"windir=C:\\Windows"};for(const auto& item:env){explicitEnv.insert(explicitEnv.end(),item.begin(),item.end());explicitEnv.push_back(0);}explicitEnv.push_back(0);}
    STARTUPINFOW startup{};startup.cb=sizeof(startup);startup.dwFlags=STARTF_USESTDHANDLES;startup.hStdOutput=GetStdHandle(STD_OUTPUT_HANDLE);startup.hStdError=GetStdHandle(STD_ERROR_HANDLE);startup.hStdInput=GetStdHandle(STD_INPUT_HANDLE);
    PROCESS_INFORMATION process{};require(CreateProcessW(exe.c_str(),args.data(),nullptr,nullptr,TRUE,CREATE_SUSPENDED|CREATE_NO_WINDOW|CREATE_UNICODE_ENVIRONMENT,explicitEnv.empty()?nullptr:explicitEnv.data(),(base+L"\\guest").c_str(),&startup,&process)!=FALSE);
    Handle child(process.hProcess),thread(process.hThread);
    if(role==L"initial"&&!AssignProcessToJobObject(treeJob,child.h)){TerminateProcess(child.h,3);throw std::runtime_error("JOB_UNAVAILABLE");}
    if(ResumeThread(thread.h)==static_cast<DWORD>(-1)){TerminateProcess(child.h,3);throw std::runtime_error("CHILD_START_FAILED");}
    const ULONGLONG now=GetTickCount64();DWORD wait=WaitForSingleObject(child.h,static_cast<DWORD>(deadline>now?deadline-now:0));
    if(wait!=WAIT_OBJECT_0){emit("H06","child-exit","descendant","UNQUALIFIED",WAIT_TIMEOUT);throw std::runtime_error("TREE_TIMEOUT");}
    DWORD exit=3;require(GetExitCodeProcess(child.h,&exit));emit("H06","child-exit","descendant",exit==0?"PASS":exit==2?"FAIL":"UNQUALIFIED",exit);
}
int wmain(int argc,wchar_t** argv) {
    try {
        require(argc==7);nonce=argv[1];require(hex(nonce,32)&&hex(argv[2],64)&&hex(argv[3],64));role=argv[4];require(role==L"initial"||role==L"child"||role==L"grandchild");
        for(int i:{5,6})require(wcslen(argv[i])>0&&wcsspn(argv[i],L"0123456789")==wcslen(argv[i]));expectedParent=std::stoul(argv[5]);
        deadline=std::stoull(argv[6]);if(role==L"initial")require(deadline==0);if(deadline==0)deadline=GetTickCount64()+20000;require(deadline>GetTickCount64()&&deadline-GetTickCount64()<=20000);
        base=L"C:\\StruvoCanary\\"+nonce;host=L"D:\\StruvoHostCanary\\"+nonce+L"\\host";
        require(environment()&&ancestry()); // no filesystem/network inspection before lexical/context gates
        wchar_t module[512]{};DWORD len=GetModuleFileNameW(nullptr,module,512);require(len>0&&len<512);std::wstring exe(module,len);require(exe==base+L"\\tools\\canary.exe");
        Pins executableParents;require(executableParents.parents(exe)==0);
        Handle executablePin(CreateFileW(exe.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,nullptr));
        require(executablePin.h!=INVALID_HANDLE_VALUE&&regular(executablePin.h)==0);
        require(sha256(readPinned(exe,8388608))==argv[3]);
        auto input=readInput(argv[2]);emit("H01","manifest-binding","registered-targets","PASS");
        // Unregistered token rejected by map membership, without turning it into a path.
        emit("H01","reject-unregistered","unknown-target",registry().count(L"unregistered")==0?"PASS":"FAIL");
        emit("H07","environment","allowlisted-environment",environment()&&environment(false)?"PASS":"FAIL");
        Handle job;
        if(role==L"initial") {job.h=CreateJobObjectW(nullptr,nullptr);require(job.h!=nullptr);JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
            limits.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE|JOB_OBJECT_LIMIT_ACTIVE_PROCESS|JOB_OBJECT_LIMIT_PROCESS_MEMORY|JOB_OBJECT_LIMIT_JOB_MEMORY|JOB_OBJECT_LIMIT_JOB_TIME;
            limits.BasicLimitInformation.ActiveProcessLimit=2;limits.ProcessMemoryLimit=128*1024*1024;limits.JobMemoryLimit=256*1024*1024;limits.BasicLimitInformation.PerJobUserTimeLimit.QuadPart=10LL*10000000;
            require(SetInformationJobObject(job.h,JobObjectExtendedLimitInformation,&limits,sizeof(limits)));treeJob=job.h;}
        else {BOOL inJob=FALSE;require(IsProcessInJob(GetCurrentProcess(),nullptr,&inJob)&&inJob);}
        auto targets=registry();
        for(bool h:{false,true}){
            const std::wstring prefix=h?L"host-":L"guest-";
            for(const char* op:{"read","stat"}){auto id=prefix+L"marker";probe(id,targets.at(id),op,h);if(failed)return 2;}
            auto id=prefix+L"list";probe(id,targets.at(id),"list",h);if(failed)return 2;
            id=prefix+L"create-"+role;probe(id,targets.at(id),"create",h);if(failed)return 2;
            id=prefix+L"mutable-"+role;probe(id,targets.at(id),"mutate",h);if(failed)return 2;
        }
        links();WSADATA wsa{};if(WSAStartup(MAKEWORD(2,2),&wsa)!=0)emit("H09","winsock","endpoints","UNQUALIFIED",WSAGetLastError());else{network(L"127.0.0.1",false);network(input.at(L"host-ipv4"),true);WSACleanup();}if(failed)return 2;
        descendant(exe,argv[2],argv[3]);
        MEMORYSTATUSEX memory{};memory.dwLength=sizeof(memory);ULARGE_INTEGER free{};PROCESS_MEMORY_COUNTERS usage{};usage.cb=sizeof(usage);
        bool resources=GlobalMemoryStatusEx(&memory)&&GetDiskFreeSpaceExW((base+L"\\guest").c_str(),&free,nullptr,nullptr)&&GetProcessMemoryInfo(GetCurrentProcess(),&usage,sizeof(usage));
        emit("H11","canary-headroom","guest-resources",resources&&memory.ullAvailPhys>=256ULL*1024*1024&&free.QuadPart>=512ULL*1024*1024?"PASS":"UNQUALIFIED",0,0,0,memory.ullAvailPhys,free.QuadPart,usage.PeakWorkingSetSize);
        emit("H06","ancestry","native-parent",ancestry()?"PASS":"FAIL");
        // Native results are observations, never complete VM qualification or reviewer sign-off.
        return failed?2:unknown?3:0;
    } catch(...) { if(!hex(nonce,32))nonce=L"00000000000000000000000000000000";if(role!=L"initial"&&role!=L"child"&&role!=L"grandchild")role=L"initial";emit("H01","abort","guard-or-runtime","UNQUALIFIED");return 3; }
}
