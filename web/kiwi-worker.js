/**
 * MorphStudio Kiwi 0.25.0 WebAssembly Worker
 * 브라우저에서 서버 없이 bab2min/kiwi(WASM)를 백그라운드 스레드로 실행합니다.
 */
import { KiwiBuilder } from "https://cdn.jsdelivr.net/npm/kiwi-nlp@0.25.0/dist/index.js";

const WASM_URL = "https://cdn.jsdelivr.net/npm/kiwi-nlp@0.25.0/dist/kiwi-wasm.wasm";
const MODEL_BASE = new URL("./kiwi-model/", import.meta.url).href;

const REQUIRED_MODEL_FILES = [
  "combiningRule.txt",
  "cong.mdl",
  "contraction.dict",
  "default.dict",
  "dialect.dict",
  "extract.mdl",
  "nounchr.mdl",
  "sj.morph",
  "typo.dict",
];

let kiwiInstance = null;

async function initEngine() {
  try {
    self.postMessage({ type: "progress", message: "Kiwi WASM 엔진 불러오는 중..." });
    const builder = await KiwiBuilder.create(WASM_URL);

    self.postMessage({ type: "progress", message: "한국어 형태소 모델 로딩 중 (최초 1회)..." });
    const modelFiles = {};
    for (const name of REQUIRED_MODEL_FILES) {
      modelFiles[name] = MODEL_BASE + name;
    }

    kiwiInstance = await builder.build({
      modelFiles,
      modelType: "cong",
      integrateAllomorph: false,
      loadDefaultDict: true,
      loadTypoDict: true,
      loadMultiDict: false,
    });

    self.postMessage({ type: "ready", version: builder.version() });
  } catch (err) {
    self.postMessage({ type: "error", message: String(err && err.message ? err.message : err) });
  }
}

self.addEventListener("message", async (e) => {
  const msg = e.data || {};
  if (msg.type === "init") {
    await initEngine();
    return;
  }
  if (msg.type === "tokenize") {
    if (!kiwiInstance) {
      self.postMessage({ type: "tokenize_error", id: msg.id, message: "Kiwi WASM not ready" });
      return;
    }
    try {
      const tokens = kiwiInstance.tokenize(msg.text || "");
      self.postMessage({ type: "tokenize_result", id: msg.id, tokens });
    } catch (err) {
      self.postMessage({ type: "tokenize_error", id: msg.id, message: String(err && err.message ? err.message : err) });
    }
  }
});
