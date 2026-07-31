import React from "react";
import ReactDOM from "react-dom/client";
import "./styles.css";

const pillars = [
  ["1 Rule Pack", "Voucher Digitalizzazione PMI Piemonte 2026"],
  ["1 input", "Preventivo o offerta tecnica PDF"],
  ["1 output", "Dossier AFOS di Pre-Ammissibilità"],
];

function App() {
  return (
    <main>
      <header className="topbar">
        <span className="brand">AFOS</span>
        <span className="owner">Yepa Research S.r.l.</span>
      </header>
      <section className="hero">
        <p className="eyebrow">AGENTIC FINANCE OS</p>
        <h1>La finanza agevolata diventa un processo verificabile.</h1>
        <p className="lead">
          AFOS trasforma fonti ufficiali, dati aziendali ed evidenze documentali
          in valutazioni riproducibili e dossier revisionabili.
        </p>
        <span className="status">Gate 0 · Technical spike</span>
      </section>
      <section className="pillars" aria-label="Perimetro MVP">
        {pillars.map(([title, body]) => (
          <article key={title}>
            <span>{title}</span>
            <h2>{body}</h2>
          </article>
        ))}
      </section>
    </main>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);

