/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 后端 API 基地址，例如 https://your-api.onrender.com/api/v1；本地开发留空走 Vite 代理 */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
