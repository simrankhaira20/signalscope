export const SOURCE_COLORS: Record<string, string> = {
  gdelt: "#6e9bd1",
  huggingface: "#d9a15b",
  github: "#7fb892",
  hackernews: "#e07856",
  openalex: "#b98ad9",
  arxiv: "#d98ab9",
  bluesky: "#5bc2d9",
};

export function sourceColor(sourceId: string): string {
  return SOURCE_COLORS[sourceId] ?? "#d9a15b";
}
