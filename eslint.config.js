import js from "@eslint/js";
import globals from "globals";
import react from "@eslint-react/eslint-plugin";
import hooks from "eslint-plugin-react-hooks";

export default [
  {
    ignores: [
      "dist/**",
      "node_modules/**",
      "runtime/**",
      "output/**",
      ".cache/**",
      "data*/**",
    ],
  },
  {
    files: [
      "src/**/*.{jsx,js}",
      "tools/*.mjs",
      "vite.config.js",
      "eslint.config.js",
    ],
    ...js.configs.recommended,
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    rules: {
      ...js.configs.recommended.rules,
      "no-unused-vars": [
        "error",
        { args: "after-used", argsIgnorePattern: "^_", caughtErrors: "none" },
      ],
      "no-empty": ["error", { allowEmptyCatch: true }],
    },
  },
  {
    files: ["src/**/*.{jsx,js}"],
    languageOptions: { globals: globals.browser },
    settings: { react: { version: "detect" } },
    plugins: { react, "react-hooks": hooks },
    rules: {
      "react/no-missing-key": "error",
      "react/no-duplicate-key": "error",
      "react/jsx-no-comment-textnodes": "error",
      "react-hooks/rules-of-hooks": "error",
    },
  },
  {
    files: ["tools/*.mjs", "vite.config.js", "eslint.config.js"],
    languageOptions: { globals: { ...globals.node, ...globals.browser } },
  },
];
