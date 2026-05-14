# React + TypeScript + Vite

**Legacy Modernizer UI:** run `modernize-web` from the repository root (Python API on port 8765), then `npm run dev` here. Requests to `/api/*` are proxied to that API (see `vite.config.ts`: `MODERNIZER_WEB_HOST` / `MODERNIZER_WEB_PORT`, default `127.0.0.1:8765`). See the root [README](../README.md) “Web UI” section.

### Installing dependencies

This app ships a `package-lock.json`. From `web/`, **`npm install`** is the most reliable path and matches typical CI.

If you use **Bun** and **`esbuild`’s postinstall** fails (for example `signal: 'SIGKILL'` while running `esbuild --version`), try in order:

1. **Clean reinstall:** `rm -rf node_modules && bun install`
2. **Fewer parallel lifecycle scripts** (reduces spikes that can get native helpers killed): `bun install --concurrent-scripts=1`
3. **Switch to npm:** `rm -rf node_modules && npm install`
4. **macOS quarantine:** if downloads were blocked, `xattr -cr node_modules` after install, or allow the binary in **Privacy & Security** if macOS reported it

### Dashboard behavior

- **Deep links:** `/?repo=<dashboard-repo-id>&tab=overview|patterns|agent|analysis|board`. Unknown `tab` values fall back to `overview`; invalid or missing `repo` is corrected once the repo list loads (replace-state updates, no extra history entries).
- **Feedback:** API mutations surface **Sonner** toasts; the root **error boundary** catches render errors with reload and “copy error”.
- **Quality checks:** `npm run build`, `npm run lint`, `npm run test`.

---

This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the ESLint configuration

If you are developing a production application, we recommend updating the configuration to enable type-aware lint rules:

```js
export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...

      // Remove tseslint.configs.recommended and replace with this
      tseslint.configs.recommendedTypeChecked,
      // Alternatively, use this for stricter rules
      tseslint.configs.strictTypeChecked,
      // Optionally, add this for stylistic rules
      tseslint.configs.stylisticTypeChecked,

      // Other configs...
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])
```

You can also install [eslint-plugin-react-x](https://github.com/Rel1cx/eslint-react/tree/main/packages/plugins/eslint-plugin-react-x) and [eslint-plugin-react-dom](https://github.com/Rel1cx/eslint-react/tree/main/packages/plugins/eslint-plugin-react-dom) for React-specific lint rules:

```js
// eslint.config.js
import reactX from 'eslint-plugin-react-x'
import reactDom from 'eslint-plugin-react-dom'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...
      // Enable lint rules for React
      reactX.configs['recommended-typescript'],
      // Enable lint rules for React DOM
      reactDom.configs.recommended,
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])
```
