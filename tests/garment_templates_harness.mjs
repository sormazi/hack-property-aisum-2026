/* Test bridge for static/garment-templates.js. */
import {
  COLOR_NAMES,
  GARMENT_TEMPLATES,
  colorFromLabel,
  templateForCategory,
} from "../static/garment-templates.js";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const data = JSON.parse(input || "{}");
const categories = Array.isArray(data.categories) ? data.categories : [];
const labels = Array.isArray(data.labels) ? data.labels : [];

process.stdout.write(
  JSON.stringify({
    templateMap: Object.fromEntries(
      categories.map((category) => [category, templateForCategory(category)]),
    ),
    colors: labels.map((label) => colorFromLabel(label)),
    colorNames: COLOR_NAMES,
    templateNames: GARMENT_TEMPLATES,
  }),
);
