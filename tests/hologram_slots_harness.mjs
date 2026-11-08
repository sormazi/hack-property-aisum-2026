/* Test bridge: Python unittest feeds look fixtures on stdin and receives the
 * real browser module's output on stdout, so the mapping is tested once. */
import { outfitSlots, eligiblePieceCount } from "../static/hologram-slots.js";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const looks = JSON.parse(input || "[]");
process.stdout.write(
  JSON.stringify(
    looks.map((look) => ({
      slots: outfitSlots(look),
      count: eligiblePieceCount(look),
    })),
  ),
);
