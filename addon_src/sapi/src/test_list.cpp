// The voice list as SAPI gets it from TokenEnums\Fasih: test_list.exe <dll>
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <sapi.h>
#include <cstdio>
static const CLSID L_ = {0xE3B5A7C2, 0x4F19, 0x4D8B, {0x9A, 0x6E, 0x2C, 0x7F, 0x1D, 0x0A, 0x5B, 0x32}};
int wmain(int, wchar_t** argv) {
	CoInitialize(nullptr);
	HMODULE m = LoadLibraryW(argv[1]);
	auto get = (HRESULT(STDAPICALLTYPE*)(REFCLSID, REFIID, void**))GetProcAddress(m, "DllGetClassObject");
	IClassFactory* cf = nullptr; get(L_, IID_IClassFactory, (void**)&cf);
	IEnumSpObjectTokens* en = nullptr;
	HRESULT hr = cf->CreateInstance(nullptr, IID_IEnumSpObjectTokens, (void**)&en);
	ULONG n = 0; if (en) en->GetCount(&n);
	printf("list %08lx: %lu voices\n", hr, n);
	for (ULONG i = 0; i < n; i++) {
		ISpObjectToken* t = nullptr; en->Item(i, &t);
		LPWSTR id = nullptr, name = nullptr, v = nullptr; t->GetId(&id); t->GetStringValue(nullptr, &name); t->GetStringValue(L"FasihVoice", &v);
		ISpDataKey* a = nullptr; LPWSTR lang = nullptr;
		if (SUCCEEDED(t->OpenKey(L"Attributes", &a))) a->GetStringValue(L"Language", &lang);
		IUnknown* e = nullptr; HRESULT c = t->CreateInstance(nullptr, CLSCTX_ALL, IID_IUnknown, (void**)&e);
		printf("  %ls | %ls | voice %ls | lang %ls | engine %08lx\n", name, id, v, lang, c);
	}
	IEnumSpObjectTokens* c2 = nullptr; en->Clone(&c2); ISpObjectToken* x[4]; ULONG got = 0; c2->Next(4, x, &got); printf("clone next %lu\n", got);
	return 0;
}
