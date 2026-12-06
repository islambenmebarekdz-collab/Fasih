// A test of fasih_sapi.dll without SAPI: loads it, makes the engine and speaks through a fake engine site into a .wav.
// test_client.exe <dll> <out.wav> <abort-after-bytes or 0>
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <mmreg.h>
#include <sapi.h>
#include <cstdio>
#include <string>
#include <vector>

struct SPVTEXTFRAG { SPVTEXTFRAG* pNext; SPVSTATE State; LPCWSTR pTextStart; ULONG ulTextLen; ULONG ulTextSrcOffset; };
struct ISpTTSEngineSite : public ISpEventSink {
	virtual DWORD STDMETHODCALLTYPE GetActions() = 0;
	virtual HRESULT STDMETHODCALLTYPE Write(const void*, ULONG, ULONG*) = 0;
	virtual HRESULT STDMETHODCALLTYPE GetRate(LONG*) = 0;
	virtual HRESULT STDMETHODCALLTYPE GetVolume(USHORT*) = 0;
	virtual HRESULT STDMETHODCALLTYPE GetSkipInfo(int*, LONG*) = 0;
	virtual HRESULT STDMETHODCALLTYPE CompleteSkip(LONG) = 0;
};
struct ISpTTSEngine : public IUnknown {
	virtual HRESULT STDMETHODCALLTYPE Speak(DWORD, REFGUID, const WAVEFORMATEX*, const SPVTEXTFRAG*, ISpTTSEngineSite*) = 0;
	virtual HRESULT STDMETHODCALLTYPE GetOutputFormat(const GUID*, const WAVEFORMATEX*, GUID*, WAVEFORMATEX**) = 0;
};
static const IID IID_E = {0xA74D7C8E, 0x4CC5, 0x4F2F, {0xA6, 0xEB, 0x80, 0x4D, 0xEE, 0x18, 0x50, 0x0E}};
static const CLSID CLSID_F = {0xE3B5A7C2, 0x4F19, 0x4D8B, {0x9A, 0x6E, 0x2C, 0x7F, 0x1D, 0x0A, 0x5B, 0x31}};

struct Site : ISpTTSEngineSite {
	std::vector<char> pcm;
	size_t abort_after = 0;
	int events = 0;
	STDMETHODIMP QueryInterface(REFIID, void**) override { return E_NOINTERFACE; }
	STDMETHODIMP_(ULONG) AddRef() override { return 1; }
	STDMETHODIMP_(ULONG) Release() override { return 1; }
	STDMETHODIMP AddEvents(const SPEVENT* e, ULONG n) override {
		for (ULONG i = 0; i < n; i++) {
			events++;
			if (e[i].eEventId == SPEI_TTS_BOOKMARK) printf("bookmark %ls at %llu\n", (const wchar_t*)e[i].lParam, e[i].ullAudioStreamOffset);
			else printf("event %d at %llu (%ld,%ld)\n", (int)e[i].eEventId, e[i].ullAudioStreamOffset, (long)e[i].lParam, (long)e[i].wParam);
		}
		return S_OK;
	}
	STDMETHODIMP GetEventInterest(ULONGLONG* p) override { *p = ~0ull; return S_OK; }
	DWORD STDMETHODCALLTYPE GetActions() override { return abort_after && pcm.size() > abort_after ? 1 : 0; }
	STDMETHODIMP Write(const void* b, ULONG n, ULONG* w) override { pcm.insert(pcm.end(), (const char*)b, (const char*)b + n); if (w) *w = n; return S_OK; }
	STDMETHODIMP GetRate(LONG* r) override { *r = 0; return S_OK; }
	STDMETHODIMP GetVolume(USHORT* v) override { *v = 100; return S_OK; }
	STDMETHODIMP GetSkipInfo(int*, LONG*) override { return S_OK; }
	STDMETHODIMP CompleteSkip(LONG) override { return S_OK; }
};

static SPVTEXTFRAG frag(const wchar_t* t, ULONG off, SPVACTIONS a = SPVA_Speak) {
	SPVTEXTFRAG f = {};
	f.State.eAction = a;
	f.State.Volume = 100;
	f.pTextStart = t;
	f.ulTextLen = (ULONG)wcslen(t);
	f.ulTextSrcOffset = off;
	return f;
}

int wmain(int argc, wchar_t** argv) {
	CoInitializeEx(nullptr, COINIT_MULTITHREADED);
	HMODULE m = LoadLibraryW(argv[1]);
	if (!m) { printf("no dll %lu\n", GetLastError()); return 1; }
	auto get = (HRESULT(STDAPICALLTYPE*)(REFCLSID, REFIID, void**))GetProcAddress(m, "DllGetClassObject");
	IClassFactory* cf = nullptr;
	if (FAILED(get(CLSID_F, IID_IClassFactory, (void**)&cf))) { printf("no factory\n"); return 1; }
	ISpTTSEngine* e = nullptr;
	if (FAILED(cf->CreateInstance(nullptr, IID_E, (void**)&e))) { printf("no engine\n"); return 1; }
	GUID fmt; WAVEFORMATEX* wf = nullptr;
	e->GetOutputFormat(nullptr, nullptr, &fmt, &wf);
	printf("format %lu Hz %d bits\n", wf->nSamplesPerSec, wf->wBitsPerSample);
	SPVTEXTFRAG f[4] = {frag(L"الله أكبر. رسالة صوتية 0:05", 0),
		frag(L"42", 30, SPVA_Bookmark), frag(L"", 0, SPVA_Silence), frag(L"مرحبا بكم", 40)};
	f[2].State.SilenceMSecs = 300;
	for (int i = 0; i < 3; i++) f[i].pNext = &f[i + 1];
	Site s;
	s.abort_after = argc > 3 ? _wtoi(argv[3]) : 0;
	DWORD t = GetTickCount();
	HRESULT hr = e->Speak(0, fmt, wf, f, &s);
	printf("speak %08lx: %.2f s of sound, %lu ms, %d events\n", hr, s.pcm.size() / 48000.0, GetTickCount() - t, s.events);
	// again: the host is already running
	Site s2; t = GetTickCount();
	e->Speak(0, fmt, wf, &f[3], &s2);
	printf("second: %.2f s of sound in %lu ms\n", s2.pcm.size() / 48000.0, GetTickCount() - t);
	FILE* o = _wfopen(argv[2], L"wb");
	DWORD n = (DWORD)s.pcm.size(), r = 24000, br = 48000, h = 36 + n, sixteen = 16; WORD one = 1, two = 2, bits = 16;
	fwrite("RIFF", 1, 4, o); fwrite(&h, 4, 1, o); fwrite("WAVEfmt ", 1, 8, o); fwrite(&sixteen, 4, 1, o); fwrite(&one, 2, 1, o); fwrite(&one, 2, 1, o);
	fwrite(&r, 4, 1, o); fwrite(&br, 4, 1, o); fwrite(&two, 2, 1, o); fwrite(&bits, 2, 1, o); fwrite("data", 1, 4, o); fwrite(&n, 4, 1, o);
	fwrite(s.pcm.data(), 1, n, o); fclose(o);
	e->Release();
	return 0;
}
