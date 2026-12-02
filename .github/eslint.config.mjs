// ESLint for the page's own scripts, run by CI (.github/workflows/tests.yml). The recommended rules only: they catch
// mistakes (undefined names, unreachable code, ...), not style. three.js in static/vendor is not ours.
import js from "@eslint/js";
import globals from "globals";

export default [
  { ignores: ["code/spellcast/static/vendor/**"] },
  {
    files: ["code/spellcast/static/js/**/*.js"],
    languageOptions: { ecmaVersion: 2024, sourceType: "module", globals: { ...globals.browser } },
    rules: {
      ...js.configs.recommended.rules,
      // A rest property drops what it leaves out on purpose ({ opened, ...state }); _name marks a value kept unused.
      "no-unused-vars": ["error", { args: "none", caughtErrors: "none", ignoreRestSiblings: true,
                                    varsIgnorePattern: "^_" }],
    },
  },
];
