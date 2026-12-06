// Fasih for SAPI5 programs (JAWS, book readers...): the SAPI5 voice.
//
// This DLL is what SAPI5 programs load. It does no speech of its own: it hands the text to fasih_sapi_host.py, which runs
// the Fasih driver from the installed NVDA add-on (with the user's settings and dictionaries), and passes the sound back to
// the program. So whatever Fasih reads in NVDA it reads the same way here, and an update of the add-on reaches it too.
//
// The NVDA add-on registers it (Tools > Fasih > Fasih in other programs) and writes where things are in
// HKCU\Software\Fasih\SAPI (or HKLM, for all users): Python (python.exe), Host (fasih_sapi_host.py), Config (NVDA's
// configuration folder). Each voice token has a "FasihVoice" value: the Fasih voice to speak with.
//
// Copyright Riad Assoum, GPL 2 like the rest of Fasih.

#define WIN32_LEAN_AND_MEAN
#define INITGUID
#include <windows.h>
#include <objbase.h>
#include <mmreg.h>
#include <sapi.h>
#include <string>
#include <vector>
#include <cstdio>
#include <cwchar>

// ---------- the engine interfaces (sapiddk.h, which MinGW does not have) ----------

struct SPVTEXTFRAG {
	SPVTEXTFRAG* pNext;
	SPVSTATE State;
	LPCWSTR pTextStart;
	ULONG ulTextLen;
	ULONG ulTextSrcOffset;
};

enum { FSPVES_CONTINUE = 0, FSPVES_ABORT = 1, FSPVES_SKIP = 2, FSPVES_RATE = 4, FSPVES_VOLUME = 8 };

struct ISpTTSEngineSite : public ISpEventSink {
	virtual DWORD STDMETHODCALLTYPE GetActions() = 0;
	virtual HRESULT STDMETHODCALLTYPE Write(const void* pBuff, ULONG cb, ULONG* pcbWritten) = 0;
	virtual HRESULT STDMETHODCALLTYPE GetRate(LONG* pRateAdjust) = 0;
	virtual HRESULT STDMETHODCALLTYPE GetVolume(USHORT* pusVolume) = 0;
	virtual HRESULT STDMETHODCALLTYPE GetSkipInfo(int* peType, LONG* plNumItems) = 0;
	virtual HRESULT STDMETHODCALLTYPE CompleteSkip(LONG ulNumSkipped) = 0;
};

struct ISpTTSEngine : public IUnknown {
	virtual HRESULT STDMETHODCALLTYPE Speak(DWORD dwSpeakFlags, REFGUID rguidFormatId, const WAVEFORMATEX* pWaveFormatEx,
		const SPVTEXTFRAG* pTextFragList, ISpTTSEngineSite* pOutputSite) = 0;
	virtual HRESULT STDMETHODCALLTYPE GetOutputFormat(const GUID* pTargetFmtId, const WAVEFORMATEX* pTargetWaveFormatEx,
		GUID* pOutputFormatId, WAVEFORMATEX** ppCoMemOutputWaveFormatEx) = 0;
};

static const IID IID_FISpTTSEngine = {0xA74D7C8E, 0x4CC5, 0x4F2F, {0xA6, 0xEB, 0x80, 0x4D, 0xEE, 0x18, 0x50, 0x0E}};
static const IID IID_FISpObjectWithToken = {0x5B559F40, 0xE952, 0x11D2, {0xBB, 0x91, 0x00, 0xC0, 0x4F, 0x8E, 0xE6, 0xC0}};
static const GUID FSPDFID_WaveFormatEx = {0xC31ADBAE, 0x527F, 0x4FF5, {0xA2, 0x30, 0xF6, 0x2B, 0xB6, 0x1F, 0xF7, 0x0C}};
// Fasih's own class: {E3B5A7C2-4F19-4D8B-9A6E-2C7F1D0A5B31}
static const CLSID CLSID_FasihVoice = {0xE3B5A7C2, 0x4F19, 0x4D8B, {0x9A, 0x6E, 0x2C, 0x7F, 0x1D, 0x0A, 0x5B, 0x31}};

// the voice list: {E3B5A7C2-4F19-4D8B-9A6E-2C7F1D0A5B32}, registered once under Voices\TokenEnums\Fasih
static const CLSID CLSID_FasihVoices = {0xE3B5A7C2, 0x4F19, 0x4D8B, {0x9A, 0x6E, 0x2C, 0x7F, 0x1D, 0x0A, 0x5B, 0x32}};
static const CLSID FCLSID_SpDataKey = {0xD9F6EE60, 0x58C9, 0x458B, {0x88, 0xE1, 0x2F, 0x90, 0x8F, 0xD7, 0xF8, 0x7C}};
static const wchar_t* VOICES_CATEGORY = L"HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\Voices";
static const wchar_t* TOKEN_PREFIX = L"HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\Voices\\TokenEnums\\Fasih\\";

static const int RATE = 24000;
static LONG g_objects = 0, g_locks = 0;
static HMODULE g_module = nullptr;

// ---------- small helpers ----------

static std::wstring reg_value(const wchar_t* name) {
	HKEY roots[] = {HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE};
	for (HKEY root : roots) {
		wchar_t buf[2048];
		DWORD size = sizeof(buf);
		if (RegGetValueW(root, L"Software\\Fasih\\SAPI", name, RRF_RT_REG_SZ | RRF_SUBKEY_WOW6464KEY, nullptr, buf, &size) == ERROR_SUCCESS)
			return buf;
	}
	return L"";
}

static void log_line(const char* text) {
	wchar_t dir[MAX_PATH];
	DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", dir, MAX_PATH);
	if (!n || n >= MAX_PATH) return;
	std::wstring path = std::wstring(dir) + L"\\Fasih\\sapi\\dll.log";
	FILE* f = _wfopen(path.c_str(), L"a");
	if (!f) return;
	SYSTEMTIME t;
	GetLocalTime(&t);
	fprintf(f, "%02d:%02d:%02d %s\n", t.wHour, t.wMinute, t.wSecond, text);
	fclose(f);
}

static std::string utf8(const wchar_t* s, size_t n) {
	if (!n) return std::string();
	int len = WideCharToMultiByte(CP_UTF8, 0, s, (int)n, nullptr, 0, nullptr, nullptr);
	std::string out(len, '\0');
	WideCharToMultiByte(CP_UTF8, 0, s, (int)n, &out[0], len, nullptr, nullptr);
	return out;
}

static void json_str(std::string& out, const std::string& s) {
	out += '"';
	for (unsigned char c : s) {
		if (c == '"') out += "\\\"";
		else if (c == '\\') out += "\\\\";
		else if (c < 0x20) { char b[8]; snprintf(b, sizeof(b), "\\u%04x", c); out += b; }
		else out += (char)c;
	}
	out += '"';
}

// ---------- the host process (one per program, shared by its voices) ----------

class Host {
public:
	Host() { InitializeCriticalSection(&lock_); }

	CRITICAL_SECTION lock_;   // one request at a time

	bool ensure() {
		if (proc_ && WaitForSingleObject(proc_, 0) == WAIT_TIMEOUT) return true;
		stop();
		std::wstring python = reg_value(L"Python"), host = reg_value(L"Host"), config = reg_value(L"Config");
		if (python.empty() || host.empty()) { log_line("not set up: run Tools > Fasih > Fasih in other programs in NVDA"); return false; }
		SECURITY_ATTRIBUTES sa = {sizeof(sa), nullptr, TRUE};
		HANDLE in_r, in_w, out_r, out_w;
		if (!CreatePipe(&in_r, &in_w, &sa, 0)) return false;
		if (!CreatePipe(&out_r, &out_w, &sa, 1 << 16)) { CloseHandle(in_r); CloseHandle(in_w); return false; }
		SetHandleInformation(in_w, HANDLE_FLAG_INHERIT, 0);
		SetHandleInformation(out_r, HANDLE_FLAG_INHERIT, 0);
		STARTUPINFOW si = {};
		si.cb = sizeof(si);
		si.dwFlags = STARTF_USESTDHANDLES;
		si.hStdInput = in_r;
		si.hStdOutput = out_w;
		si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
		std::wstring cmd = L"\"" + python + L"\" -X utf8 -s -E \"" + host + L"\"";
		// the environment: the program's own, with where NVDA's configuration is
		if (!config.empty()) SetEnvironmentVariableW(L"FASIH_NVDA_CONFIG", config.c_str());
		PROCESS_INFORMATION pi = {};
		std::vector<wchar_t> line(cmd.begin(), cmd.end());
		line.push_back(0);
		BOOL ok = CreateProcessW(nullptr, line.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW,
			nullptr, nullptr, &si, &pi);
		CloseHandle(in_r);
		CloseHandle(out_w);
		if (!ok) { CloseHandle(in_w); CloseHandle(out_r); log_line("python.exe could not be started"); return false; }
		CloseHandle(pi.hThread);
		proc_ = pi.hProcess; in_ = in_w; out_ = out_r;
		char kind; std::string payload;
		if (!read(kind, payload) || kind != 'J') {
			log_line(("the host did not start: " + payload).c_str());
			stop();
			return false;
		}
		return true;
	}

	void stop() {
		if (in_) CloseHandle(in_);
		if (out_) CloseHandle(out_);
		if (proc_) {
			if (WaitForSingleObject(proc_, 2000) == WAIT_TIMEOUT) TerminateProcess(proc_, 1);
			CloseHandle(proc_);
		}
		in_ = out_ = proc_ = nullptr;
	}

	bool write(const std::string& s) {
		DWORD done = 0;
		return in_ && WriteFile(in_, s.data(), (DWORD)s.size(), &done, nullptr) && done == s.size();
	}

	bool read_exact(void* buf, DWORD n) {
		char* p = (char*)buf;
		while (n) {
			DWORD got = 0;
			if (!out_ || !ReadFile(out_, p, n, &got, nullptr) || !got) return false;
			p += got; n -= got;
		}
		return true;
	}

	bool read(char& kind, std::string& payload) {
		unsigned char head[5];
		if (!read_exact(head, 5)) return false;
		kind = (char)head[0];
		DWORD n = head[1] | (head[2] << 8) | (head[3] << 16) | ((DWORD)head[4] << 24);
		payload.resize(n);
		return n == 0 || read_exact(&payload[0], n);
	}

	// bytes available without blocking (to notice a stop between two pieces of sound)
	bool waiting() {
		DWORD avail = 0;
		return out_ && PeekNamedPipe(out_, nullptr, 0, nullptr, &avail, nullptr) && avail > 0;
	}

private:
	HANDLE proc_ = nullptr, in_ = nullptr, out_ = nullptr;
};

static Host g_host;

// ---------- the engine ----------

struct Piece {           // what one request to the host carries, or a silence
	std::string json_items;
	ULONG silence_ms = 0;
	std::vector<std::wstring> marks;               // bookmark names, by mark number
	std::vector<std::pair<ULONG, ULONG>> sentences; // (offset, length) in the program's text, mark 0x40000000 + n
};

class Engine : public ISpTTSEngine, public ISpObjectWithToken {
public:
	Engine() { InterlockedIncrement(&g_objects); }
	virtual ~Engine() {
		if (token_) token_->Release();
		InterlockedDecrement(&g_objects);
	}

	// IUnknown
	STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
		if (!ppv) return E_POINTER;
		if (IsEqualIID(riid, IID_IUnknown) || IsEqualIID(riid, IID_FISpTTSEngine)) *ppv = static_cast<ISpTTSEngine*>(this);
		else if (IsEqualIID(riid, IID_FISpObjectWithToken)) *ppv = static_cast<ISpObjectWithToken*>(this);
		else { *ppv = nullptr; return E_NOINTERFACE; }
		AddRef();
		return S_OK;
	}
	STDMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&refs_); }
	STDMETHODIMP_(ULONG) Release() override {
		LONG r = InterlockedDecrement(&refs_);
		if (!r) delete this;
		return r;
	}

	// ISpObjectWithToken
	STDMETHODIMP SetObjectToken(ISpObjectToken* token) override {
		if (!token) return E_INVALIDARG;
		if (token_) token_->Release();
		token_ = token;
		token_->AddRef();
		LPWSTR v = nullptr;
		if (SUCCEEDED(token_->GetStringValue(L"FasihVoice", &v)) && v) {
			voice_ = utf8(v, wcslen(v));
			CoTaskMemFree(v);
		}
		return S_OK;
	}
	STDMETHODIMP GetObjectToken(ISpObjectToken** token) override {
		if (!token) return E_POINTER;
		*token = token_;
		if (token_) token_->AddRef();
		return token_ ? S_OK : S_FALSE;
	}

	// ISpTTSEngine
	STDMETHODIMP GetOutputFormat(const GUID*, const WAVEFORMATEX*, GUID* fmt_id, WAVEFORMATEX** fmt) override {
		if (!fmt_id || !fmt) return E_POINTER;
		WAVEFORMATEX* w = (WAVEFORMATEX*)CoTaskMemAlloc(sizeof(WAVEFORMATEX));
		if (!w) return E_OUTOFMEMORY;
		w->wFormatTag = WAVE_FORMAT_PCM;
		w->nChannels = 1;
		w->nSamplesPerSec = RATE;
		w->wBitsPerSample = 16;
		w->nBlockAlign = 2;
		w->nAvgBytesPerSec = RATE * 2;
		w->cbSize = 0;
		*fmt_id = FSPDFID_WaveFormatEx;
		*fmt = w;
		return S_OK;
	}

	STDMETHODIMP Speak(DWORD, REFGUID, const WAVEFORMATEX*, const SPVTEXTFRAG* frags, ISpTTSEngineSite* site) override {
		if (!site) return E_POINTER;
		std::vector<Piece> pieces = split(frags);
		EnterCriticalSection(&g_host.lock_);
		offset_ = 0;
		HRESULT hr = S_OK;
		for (Piece& p : pieces) {
			if (site->GetActions() & FSPVES_ABORT) break;
			if (p.silence_ms) { silence(site, p.silence_ms); continue; }
			if (p.json_items.size() <= 2) continue;
			if (!say(p, site)) { hr = S_OK; break; }   // the host failed: say nothing rather than break the program
		}
		LeaveCriticalSection(&g_host.lock_);
		return hr;
	}

private:
	LONG refs_ = 1;
	ISpObjectToken* token_ = nullptr;
	std::string voice_;
	ULONGLONG offset_ = 0;     // bytes of sound written in this Speak
	static LONG next_id_;

	static bool sentence_end(const wchar_t* s, ULONG i, ULONG n) {
		wchar_t c = s[i];
		if (c == L'\n') return true;
		if (c == L'.' || c == L'!' || c == L'?' || c == 0x061F || c == 0x06D4)
			return i + 1 >= n || iswspace(s[i + 1]);
		return false;
	}

	std::vector<Piece> split(const SPVTEXTFRAG* f) {
		std::vector<Piece> out(1);
		bool chars = false;
		auto item = [&](const std::string& s) {
			std::string& j = out.back().json_items;
			j += j.empty() ? "[" : ",";
			j += s;
		};
		for (; f; f = f->pNext) {
			switch (f->State.eAction) {
			case SPVA_Silence: {
				Piece s; s.silence_ms = f->State.SilenceMSecs;
				out.push_back(s);
				out.push_back(Piece());
				chars = false;
				break;
			}
			case SPVA_Bookmark: {
				Piece& p = out.back();
				p.marks.push_back(std::wstring(f->pTextStart, f->ulTextLen));
				item("{\"mark\":" + std::to_string(p.marks.size() - 1) + "}");
				break;
			}
			case SPVA_Speak: case SPVA_Pronounce: case SPVA_SpellOut: {
				bool spell = f->State.eAction == SPVA_SpellOut;
				if (spell != chars) { item(spell ? "{\"chars\":true}" : "{\"chars\":false}"); chars = spell; }
				// a mark at each sentence: sentence boundary events, for programs that follow the reading
				ULONG start = 0;
				for (ULONG i = 0; i <= f->ulTextLen; i++) {
					if (i < f->ulTextLen && !sentence_end(f->pTextStart, i, f->ulTextLen)) continue;
					ULONG end = i < f->ulTextLen ? i + 1 : i;
					if (end > start) {
						std::wstring part(f->pTextStart + start, end - start);
						bool blank = true;
						for (wchar_t c : part) if (!iswspace(c)) { blank = false; break; }
						if (!blank) {
							Piece& p = out.back();
							p.sentences.push_back({f->ulTextSrcOffset + start, end - start});
							item("{\"mark\":" + std::to_string(0x40000000 + (int)p.sentences.size() - 1) + "}");
						}
						std::string t;
						json_str(t, utf8(part.c_str(), part.size()));
						item(t);
					}
					start = end;
				}
				break;
			}
			default:
				break;
			}
		}
		for (Piece& p : out)
			if (!p.silence_ms) p.json_items += p.json_items.empty() ? "[]" : "]";
		return out;
	}

	void silence(ISpTTSEngineSite* site, ULONG ms) {
		std::vector<char> zero((size_t)RATE * 2 / 1000 * (ms > 10000 ? 10000 : ms), 0);
		ULONG written = 0;
		if (!zero.empty()) site->Write(zero.data(), (ULONG)zero.size(), &written);
		offset_ += zero.size();
	}

	std::string request(const Piece& p, ISpTTSEngineSite* site, LONG id) {
		LONG rate = 0;
		USHORT volume = 100;
		site->GetRate(&rate);
		site->GetVolume(&volume);
		LONG r = 50 + rate * 5;        // SAPI -10..10 -> Fasih 0..100 (50: the voice's normal speed)
		if (r < 0) r = 0;
		if (r > 100) r = 100;
		std::string s = "{\"op\":\"speak\",\"id\":" + std::to_string(id) + ",\"voice\":";
		json_str(s, voice_);
		s += ",\"rate\":" + std::to_string(r) + ",\"volume\":" + std::to_string(volume > 100 ? 100 : volume) + ",\"items\":" + p.json_items + "}\n";
		return s;
	}

	void event_mark(const Piece& p, int mark, ISpTTSEngineSite* site) {
		SPEVENT ev = {};
		ev.ullAudioStreamOffset = offset_;
		if (mark >= 0x40000000) {
			size_t n = (size_t)(mark - 0x40000000);
			if (n >= p.sentences.size()) return;
			ev.eEventId = SPEI_SENTENCE_BOUNDARY;
			ev.elParamType = SPET_LPARAM_IS_UNDEFINED;
			ev.lParam = p.sentences[n].first;
			ev.wParam = p.sentences[n].second;
			site->AddEvents(&ev, 1);
			ev.eEventId = SPEI_WORD_BOUNDARY;      // the sentence's first word: enough for a program to follow along
			site->AddEvents(&ev, 1);
		} else if (mark >= 0 && (size_t)mark < p.marks.size()) {
			ev.eEventId = SPEI_TTS_BOOKMARK;
			ev.elParamType = SPET_LPARAM_IS_STRING;
			ev.wParam = (WPARAM)_wtol(p.marks[mark].c_str());
			ev.lParam = (LPARAM)p.marks[mark].c_str();
			site->AddEvents(&ev, 1);
		}
	}

	bool say(const Piece& p, ISpTTSEngineSite* site) {
		for (int attempt = 0; attempt < 2; attempt++) {
			if (!g_host.ensure()) return false;
			LONG id = InterlockedIncrement(&next_id_);
			if (!g_host.write(request(p, site, id))) { g_host.stop(); continue; }   // the host had left (idle): start it again
			bool aborted = false, any = false;
			for (;;) {
				char kind; std::string data;
				if (!g_host.read(kind, data)) { g_host.stop(); break; }
				if (kind == 'D') {
					LONG done = data.size() >= 4 ? *(const LONG*)data.data() : 0;
					if (done == id) return true;
					continue;                       // the end of an earlier request
				}
				if (!aborted && (site->GetActions() & (FSPVES_ABORT | FSPVES_SKIP))) {
					if (site->GetActions() & FSPVES_SKIP) site->CompleteSkip(0);
					g_host.write("{\"op\":\"cancel\"}\n");
					aborted = true;
				}
				if (aborted) continue;
				if (kind == 'A' && !data.empty()) {
					any = true;
					ULONG written = 0;
					if (FAILED(site->Write(data.data(), (ULONG)data.size(), &written))) {
						g_host.write("{\"op\":\"cancel\"}\n");
						aborted = true;
					}
					offset_ += data.size();
				} else if (kind == 'M' && data.size() >= 4) {
					event_mark(p, *(const int*)data.data(), site);
				} else if (kind == 'E') {
					log_line(("host: " + data).c_str());
				}
			}
			if (aborted || any) return false;      // the host died in the middle: do not say it twice
		}
		return false;
	}
};

LONG Engine::next_id_ = 0;

// ---------- the voice list ----------
// SAPI asks the class registered under Voices\TokenEnums\Fasih for its voices each time a program lists them. The voices
// themselves are kept by the NVDA add-on in HKCU\Software\Fasih\SAPI\Tokens (one key per voice, with the usual token
// values and Attributes): the add-on updates that list whenever voices are installed or removed, with no administrator
// rights; only TokenEnums\Fasih and the class need them, once. Enabled=0 there hides the voices.

class TokenList : public IEnumSpObjectTokens {
public:
	explicit TokenList(const std::vector<ISpObjectToken*>& t, ULONG pos = 0) : tokens_(t), pos_(pos) {
		for (ISpObjectToken* x : tokens_) x->AddRef();
		InterlockedIncrement(&g_objects);
	}
	virtual ~TokenList() {
		for (ISpObjectToken* x : tokens_) x->Release();
		InterlockedDecrement(&g_objects);
	}
	STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
		if (!ppv) return E_POINTER;
		if (IsEqualIID(riid, IID_IUnknown) || IsEqualIID(riid, IID_IEnumSpObjectTokens)) { *ppv = this; AddRef(); return S_OK; }
		*ppv = nullptr;
		return E_NOINTERFACE;
	}
	STDMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&refs_); }
	STDMETHODIMP_(ULONG) Release() override { LONG r = InterlockedDecrement(&refs_); if (!r) delete this; return r; }
	STDMETHODIMP Next(ULONG n, ISpObjectToken** out, ULONG* fetched) override {
		if (!out) return E_POINTER;
		ULONG k = 0;
		while (k < n && pos_ < tokens_.size()) { out[k] = tokens_[pos_++]; out[k]->AddRef(); k++; }
		if (fetched) *fetched = k;
		else if (n != 1) return E_POINTER;
		return k == n ? S_OK : S_FALSE;
	}
	STDMETHODIMP Skip(ULONG n) override { pos_ += n; if (pos_ > tokens_.size()) { pos_ = (ULONG)tokens_.size(); return S_FALSE; } return S_OK; }
	STDMETHODIMP Reset() override { pos_ = 0; return S_OK; }
	STDMETHODIMP Clone(IEnumSpObjectTokens** out) override {
		if (!out) return E_POINTER;
		*out = new (std::nothrow) TokenList(tokens_, pos_);
		return *out ? S_OK : E_OUTOFMEMORY;
	}
	STDMETHODIMP Item(ULONG i, ISpObjectToken** out) override {
		if (!out) return E_POINTER;
		if (i >= tokens_.size()) return (HRESULT)0x80045039L;   // SPERR_NO_MORE_ITEMS
		*out = tokens_[i];
		(*out)->AddRef();
		return S_OK;
	}
	STDMETHODIMP GetCount(ULONG* n) override { if (!n) return E_POINTER; *n = (ULONG)tokens_.size(); return S_OK; }

	static TokenList* load() {
		std::vector<ISpObjectToken*> tokens;
		HKEY base;
		if (RegOpenKeyExW(HKEY_CURRENT_USER, L"Software\\Fasih\\SAPI", 0, KEY_READ, &base) == ERROR_SUCCESS) {
			DWORD enabled = 1, size = sizeof(enabled);
			RegGetValueW(base, nullptr, L"Enabled", RRF_RT_REG_DWORD, nullptr, &enabled, &size);
			HKEY list;
			if (enabled && RegOpenKeyExW(base, L"Tokens", 0, KEY_READ, &list) == ERROR_SUCCESS) {
				wchar_t name[256];
				for (DWORD i = 0;; i++) {
					DWORD len = 256;
					if (RegEnumKeyExW(list, i, name, &len, nullptr, nullptr, nullptr, nullptr) != ERROR_SUCCESS) break;
					ISpObjectToken* t = make_token(list, name);
					if (t) tokens.push_back(t);
				}
				RegCloseKey(list);
			}
			RegCloseKey(base);
		}
		TokenList* l = new (std::nothrow) TokenList(tokens);
		for (ISpObjectToken* x : tokens) x->Release();
		return l;
	}

private:
	LONG refs_ = 1;
	std::vector<ISpObjectToken*> tokens_;
	ULONG pos_;

	static ISpObjectToken* make_token(HKEY list, const wchar_t* name) {
		HKEY key;
		if (RegOpenKeyExW(list, name, 0, KEY_READ, &key) != ERROR_SUCCESS) return nullptr;
		ISpRegDataKey* data = nullptr;
		ISpObjectTokenInit* token = nullptr;
		if (FAILED(CoCreateInstance(FCLSID_SpDataKey, nullptr, CLSCTX_INPROC_SERVER, IID_ISpRegDataKey, (void**)&data))) {
			RegCloseKey(key);
			return nullptr;
		}
		HRESULT hr = data->SetKey(key, TRUE);      // the data key owns the registry key from here
		if (FAILED(hr)) RegCloseKey(key);
		if (SUCCEEDED(hr)) hr = CoCreateInstance(CLSID_SpObjectToken, nullptr, CLSCTX_INPROC_SERVER, IID_ISpObjectTokenInit, (void**)&token);
		if (SUCCEEDED(hr)) hr = token->InitFromDataKey(VOICES_CATEGORY, (std::wstring(TOKEN_PREFIX) + name).c_str(), data);
		data->Release();
		if (FAILED(hr)) {
			if (token) token->Release();
			return nullptr;
		}
		return token;
	}
};

// ---------- the class factory and the DLL's exports ----------

class Factory : public IClassFactory {
public:
	STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
		if (!ppv) return E_POINTER;
		if (IsEqualIID(riid, IID_IUnknown) || IsEqualIID(riid, IID_IClassFactory)) { *ppv = this; return S_OK; }
		*ppv = nullptr;
		return E_NOINTERFACE;
	}
	STDMETHODIMP_(ULONG) AddRef() override { return 2; }
	STDMETHODIMP_(ULONG) Release() override { return 1; }
	explicit Factory(bool list) : list_(list) {}
	STDMETHODIMP CreateInstance(IUnknown* outer, REFIID riid, void** ppv) override {
		if (outer) return CLASS_E_NOAGGREGATION;
		if (list_) {
			TokenList* l = TokenList::load();
			if (!l) return E_OUTOFMEMORY;
			HRESULT hr = l->QueryInterface(riid, ppv);
			l->Release();
			return hr;
		}
		Engine* e = new (std::nothrow) Engine();
		if (!e) return E_OUTOFMEMORY;
		HRESULT hr = e->QueryInterface(riid, ppv);
		e->Release();
		return hr;
	}
	STDMETHODIMP LockServer(BOOL lock) override {
		if (lock) InterlockedIncrement(&g_locks); else InterlockedDecrement(&g_locks);
		return S_OK;
	}
private:
	bool list_;
};

static Factory g_factory(false), g_list_factory(true);

extern "C" {

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID) {
	if (reason == DLL_PROCESS_ATTACH) { g_module = h; DisableThreadLibraryCalls(h); }
	return TRUE;
}

HRESULT STDAPICALLTYPE DllGetClassObject(REFCLSID clsid, REFIID riid, void** ppv) {
	if (IsEqualCLSID(clsid, CLSID_FasihVoice)) return g_factory.QueryInterface(riid, ppv);
	if (IsEqualCLSID(clsid, CLSID_FasihVoices)) return g_list_factory.QueryInterface(riid, ppv);
	return CLASS_E_CLASSNOTAVAILABLE;
}

HRESULT STDAPICALLTYPE DllCanUnloadNow() {
	// the host process stays with the program: never unloaded while it runs
	return S_FALSE;
}

// registration is done by the NVDA add-on (it knows the voices); these keep regsvr32 from complaining
HRESULT STDAPICALLTYPE DllRegisterServer() { return S_OK; }
HRESULT STDAPICALLTYPE DllUnregisterServer() { return S_OK; }

}
