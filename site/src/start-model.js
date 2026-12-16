// Front-door questions, kept free of DOM imports so tests can load them.

/** Each question routes to an existing page. `lines` is the city's availability entry. */
export function questions(city, entry, name = "the city") {
  const q = (text, detail, href) => ({ text, detail, href });
  const lines = entry?.payment_lines;
  const purposes = entry?.purposes;
  return [
    q(`Who did ${name} pay the most?`, "The largest payees in the latest full year, and what each was paid for.",
      `./?city=${city}#leads`),
    q(`Did ${name} pay a company I know?`, "Look up any payee by name and see every year it was paid.",
      `./?city=${city}#search`),
    lines
      ? q(`What did ${name} pay for something specific?`, "Search every payment line by what it was for: try fireworks, consulting or a street name.",
        `./payment-search.html?city=${city}`)
      : purposes
      ? q(`What did ${name} pay for something specific?`, "Search what payments were for, such as asphalt or software, and see who was paid and how much. This city publishes totals, not each check.",
        `./payment-search.html?city=${city}`)
      : q(`What kinds of things does ${name} pay for?`, "Start with spending categories and open the payees inside them.",
        `./?city=${city}#spending`),
    ...(lines ? [q("Which payments repeat or arrive close together?",
      "Compare dates and amounts, then inspect the underlying lines.",
      `./patterns.html?city=${city}`)] : []),
    q("Who is being paid more than last year, and who is new?", "Big jumps, new names and big drops, each a place to start asking.",
      `./investigate.html?city=${city}`),
    q(`Where does ${name}’s money come from, and what does it owe?`, "Payments next to the sales tax the city received and the bonds it still owes.",
      `./?city=${city}#overview`),
    q("How do I get the contract, invoice or approval behind a payment?", "Ready-to-edit public information requests for what these records leave out.",
      `./?city=${city}#ask`),
    q(`How does ${name} compare with other cities?`, "Payments, sales tax and debt per resident, side by side.",
      "./compare.html"),
  ];
}
