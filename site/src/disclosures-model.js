// Words for the "Disclosed contracts" part of a payee's details (Form 1295 certificates).
// The data has counts of people by role, never their names.

export const DISCLOSURES_SHOWN = 10;

const ROLES = {
  controlling: "with a controlling interest",
  intermediary: "acting as intermediary",
  both: "with a controlling interest and acting as intermediary",
  unspecified: "with no role given",
};
const ORDER = Object.keys(ROLES);

/** "2 people with a controlling interest; Acme Holdings LLC, with a controlling interest" */
export function interestWords(people, organizations) {
  const parts = ORDER.filter((role) => people[role])
    .map((role) => `${people[role]} ${people[role] === 1 ? "person" : "people"} ${ROLES[role]}`);
  for (const [name, role] of organizations.filter(([n]) => n)) parts.push(`${name}, ${ROLES[role]}`);
  for (const role of ORDER) {
    const n = organizations.filter(([name, r]) => !name && r === role).length;
    if (n) parts.push(`${n} trust${n === 1 ? "" : "s"} or other part${n === 1 ? "y" : "ies"} ${ROLES[role]} (name withheld)`);
  }
  return parts.length ? parts.join("; ") : "None listed";
}

export function disclosureIntro(count, city) {
  if (!count) {
    return "No state contract disclosure (Form 1295) for this city matched this name. That doesn’t mean one is missing: " +
      "not every contract needs one, and the company may have filed under another spelling.";
  }
  return `For some contracts, a company must tell the state who controls it and who was paid to help arrange the deal (Form 1295). ` +
    `${count === 1 ? "This certificate" : "These certificates"} for the City of ${city} matched this payee by company name. ` +
    "They don’t say how much was paid, and the payments above may be for other work. People are counted, not named.";
}
