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

// Entity Explorer's landscape view colors nodes by type. "topic" here
// means a controlled-taxonomy topic (processing/classification/topics.py)
// -- a separate system from the entity_type "research_topic" (an actual
// resolved entity, e.g. topic-ai-agents), so the two get distinct colors
// even though their names can look alike (see docs/data_model.md).
export const ENTITY_TYPE_COLORS: Record<string, string> = {
  organization: "#6e9bd1",
  model: "#d9a15b",
  product: "#7fb892",
  person: "#e07856",
  technology: "#b98ad9",
  research_topic: "#d98ab9",
  topic: "#5bc2d9",
};

export function entityTypeColor(entityType: string): string {
  return ENTITY_TYPE_COLORS[entityType] ?? "#9aa3b5";
}
