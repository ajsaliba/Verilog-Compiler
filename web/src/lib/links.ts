export const REPO_URL = "https://github.com/ajsaliba/Verilog-Compiler";
export const docUrl = (file: string) => `${REPO_URL}/blob/main/${file}`;

export const DOCS = {
  language: docUrl("docs/language-reference.md"),
  architecture: docUrl("docs/architecture.md"),
  visualization: docUrl("docs/visualization.md"),
  webUi: docUrl("docs/web-ui.md"),
  changelog: docUrl("CHANGELOG.md"),
  contributing: docUrl("CONTRIBUTING.md"),
  license: docUrl("LICENSE"),
  issues: `${REPO_URL}/issues`,
};
