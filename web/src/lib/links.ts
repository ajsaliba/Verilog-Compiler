export const REPO_URL = "https://github.com/ajsaliba/Verilog-Compiler";
export const docUrl = (file: string) => `${REPO_URL}/blob/main/${file}`;

/** One command, no clone: pip builds the package straight from the repository. */
export const INSTALL = `pip install git+${REPO_URL}.git`;

/** The site stays brief; everything technical lives in the repository. */
export const DOCS = {
  readme: `${REPO_URL}#readme`,
  install: `${REPO_URL}#install`,
  examples: `${REPO_URL}/tree/main/examples`,
  language: docUrl("docs/language-reference.md"),
  architecture: docUrl("docs/architecture.md"),
  visualization: docUrl("docs/visualization.md"),
  fpga: docUrl("docs/fpga-guide.md"),
  webUi: docUrl("docs/web-ui.md"),
  changelog: docUrl("CHANGELOG.md"),
  contributing: docUrl("CONTRIBUTING.md"),
  license: docUrl("LICENSE"),
  issues: `${REPO_URL}/issues`,
  bugReport: `${REPO_URL}/issues/new?template=bug_report.yml`,
  featureRequest: `${REPO_URL}/issues/new?template=language_feature.yml`,
  pulls: `${REPO_URL}/pulls`,
  releases: `${REPO_URL}/releases`,
};
