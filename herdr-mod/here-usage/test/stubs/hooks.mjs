import { existsSync } from "node:fs";
import { registerHooks } from "node:module";
import { fileURLToPath } from "node:url";

const HOST = new URL("./host.mjs", import.meta.url).href;
const HOST_MODULES = new Set(["gpui-kit", "gpui-base", "herdr"]);
const MOD_ROOT = new URL("../../", import.meta.url).href;
// features.js 는 설치 때 herdr-mod/_shared/ 에서 mod 폴더로 복사된다 — 저장소에는 없으니 시험에서는 원본을 쓴다.
const SHARED_FEATURES = new URL("../../../_shared/features.js", import.meta.url).href;

registerHooks({
  resolve(spec, context, next) {
    if (HOST_MODULES.has(spec)) return { url: HOST, shortCircuit: true };
    if (spec.endsWith("features.js") && context.parentURL?.startsWith(MOD_ROOT)) {
      const local = new URL(spec, context.parentURL);
      if (local.href === `${MOD_ROOT}features.js` && !existsSync(fileURLToPath(local))) return { url: SHARED_FEATURES, shortCircuit: true };
    }
    return next(spec, context);
  },
});
