// A test through SAPI itself: lists the voices and speaks with Fasih's into a .wav (test_sapi.exe out.wav).
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <sapi.h>
#include <sphelper.h>
#include <cstdio>
int wmain(int argc, wchar_t** argv) {
	CoInitialize(nullptr);
	ISpObjectTokenCategory* cat = nullptr;
	HRESULT hr = CoCreateInstance(CLSID_SpObjectTokenCategory, nullptr, CLSCTX_ALL, IID_ISpObjectTokenCategory, (void**)&cat);
	printf("category %08lx\n", hr);
	hr = cat->SetId(L"HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\Voices", FALSE);
	IEnumSpObjectTokens* en = nullptr;
	hr = cat->EnumTokens(nullptr, nullptr, &en);
	ULONG n = 0; if (en) en->GetCount(&n);
	printf("enum %08lx: %lu voices\n", hr, n);
	ISpObjectToken* fasih = nullptr;
	for (ULONG i = 0; i < n; i++) {
		ISpObjectToken* t; en->Item(i, &t);
		LPWSTR id = nullptr, name = nullptr; t->GetId(&id); t->GetStringValue(nullptr, &name);
		printf("  %ls | %ls\n", name ? name : L"?", id);
		if (!fasih && wcsstr(id, L"Fasih")) { fasih = t; t->AddRef(); }
		t->Release();
	}
	if (!fasih) return 2;
	ISpVoice* v = nullptr;
	hr = CoCreateInstance(CLSID_SpVoice, nullptr, CLSCTX_ALL, IID_ISpVoice, (void**)&v);
	printf("voice %08lx setvoice %08lx\n", hr, v->SetVoice(fasih));
	ISpStream* s = nullptr;
	hr = CoCreateInstance(CLSID_SpStream, nullptr, CLSCTX_ALL, IID_ISpStream, (void**)&s);
	WAVEFORMATEX wf = {WAVE_FORMAT_PCM, 1, 24000, 48000, 2, 16, 0};
	GUID fmt = {0xC31ADBAE, 0x527F, 0x4FF5, {0xA2, 0x30, 0xF6, 0x2B, 0xB6, 0x1F, 0xF7, 0x0C}};
	if (s) hr = s->BindToFile(argv[1], SPFM_CREATE_ALWAYS, &fmt, &wf, 0);
	printf("stream %08lx\n", hr);
	if (s) printf("output %08lx\n", v->SetOutput(s, TRUE));
	hr = v->Speak(L"الله أكبر، الساعة 1 ظهرا.", 0, nullptr);
	printf("speak %08lx\n", hr);
	v->WaitUntilDone(30000);
	if (s) s->Close();
	return 0;
}
