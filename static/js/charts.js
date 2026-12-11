let waveChartInstance = null, windChartInstance = null, tideChartInstance = null;
let picoAtualObj = null;
let idxHoraAtual = 0;
let unidadeVento = "kt";

function criarDegradeAzul(ctx, chartArea) {
  const g = ctx.createLinearGradient(0, chartArea.bottom, 0, chartArea.top);
  g.addColorStop(0, "rgba(56, 189, 248, 0.06)");
  g.addColorStop(1, "rgba(2, 132, 199, 0.28)");
  return g;
}

function atualizarPainelTecnico() {
  if (!picoAtualObj || !picoAtualObj.pontos_horarios || !picoAtualObj.pontos_horarios[idxHoraAtual]) return;
  const h = picoAtualObj.pontos_horarios[idxHoraAtual];

  // 1. Resumo Ondas
  const altCurta = h.altura_corpo.split("•")[0].trim();
  const statusOnda = h.onda < 0.9 ? "Ondas calmas" : (h.onda <= 1.5 ? "Séries regulares" : "Mar pesado");
  document.getElementById("detalhe-onda-resumo").innerHTML = `<span>🌊</span> <span>${altCurta} • ${statusOnda}</span>`;

  // 2. Resumo Vento e Trancos
  const valVento = unidadeVento === "kt" ? `${(h.vento / 1.852).toFixed(0)} nós` : `${h.vento.toFixed(0)} km/h`;
  const dirCurta = h.vento_frase.includes("Da terra") ? "Sopra pra fora" : (h.vento_frase.includes("Direto") ? "Sopra pra praia" : "Vem de lado");
  const adjetivoVento = h.vento / 1.852 <= 18 ? "Vento gostoso" : "Vento forte";
  document.getElementById("detalhe-vento-resumo").innerHTML = `<span>💨</span> <span>${adjetivoVento} (${valVento}) • ${dirCurta}</span>`;

  // 3. Força da Onda (Termómetro 3 etapas)
  let stageText = "Fraca (fácil)";
  let dicaText = "Onda tranquila, boa para quem está aprendendo";
  let pct = 18;
  if (h.potencia >= 11.0) {
    stageText = "Pesada (cuidado)";
    dicaText = "Onda com muita pressão; indicada apenas para quem já tem experiência";
    pct = 84;
  } else if (h.potencia >= 4.0) {
    stageText = "Moderada";
    dicaText = "Boa energia para manobrar e ganhar velocidade na parede";
    pct = 50;
  }
  document.getElementById("detalhe-forca-resumo").innerHTML = `<span>💪</span> <span>${stageText} • ${h.potencia >= 11 ? "Exige atenção" : "Boa para praticar"}</span>`;
  document.getElementById("power-stage-badge").innerText = stageText;
  document.getElementById("detalhe-forca-dica").innerText = dicaText;
  const dot = document.getElementById("power-gauge-dot");
  if (dot) dot.style.left = `${pct}%`;

  // 4. Nível da Maré (identifica hora mais funda)
  let horaCheia = "17h";
  let maxMare = -1;
  picoAtualObj.pontos_horarios.forEach(pt => {
    if (pt.mare > maxMare) { maxMare = pt.mare; horaCheia = pt.hora; }
  });
  const statusMare = h.mare_frase.includes("Subindo") ? "Maré subindo" : "Maré baixando";
  document.getElementById("detalhe-mare-resumo").innerHTML = `<span>⚓</span> <span>${statusMare} • Mais funda às ${horaCheia}</span>`;
}

function atualizarHoraNoHero(idxHora) {
  idxHoraAtual = idxHora;
  if (!picoAtualObj || !picoAtualObj.pontos_horarios || !picoAtualObj.pontos_horarios[idxHora]) return;
  const h = picoAtualObj.pontos_horarios[idxHora];

  document.getElementById("scrubber-hora-badge").innerText = h.hora;
  document.getElementById("hero-nota").innerHTML = `${h.score}<span class="text-2xl font-semibold opacity-80">/10</span>`;
  document.getElementById("hero-selo").innerText = `● ${h.selo_hero}`;
  document.getElementById("hero-frase").innerText = h.traducao_1_linha;
  document.getElementById("hero-equipamento").innerText = h.equipamento_curto;
  document.getElementById("hero-alerta").innerText = h.alerta_hero;

  const heroCard = document.getElementById("hero-card");
  if (heroCard) heroCard.style.backgroundColor = h.badge_hex;

  document.getElementById("trad-vento").innerText = h.vento_simples;
  document.getElementById("trad-direcao").innerText = h.vento_frase;
  document.getElementById("trad-ondas").innerText = h.altura_corpo;
  document.getElementById("trad-mare").innerText = h.mare_frase;

  atualizarPainelTecnico();

  document.querySelectorAll(".scrubber-pill-btn").forEach((btn, i) => {
    btn.className = i === idxHora
      ? "scrubber-pill-btn py-2 px-1.5 rounded-2xl text-center bg-[#0284C7] text-white shadow-sm transition flex flex-col items-center"
      : "scrubber-pill-btn py-2 px-1.5 rounded-2xl text-center bg-slate-100 text-slate-700 hover:bg-slate-200 transition flex flex-col items-center";
  });
}

function inicializarScrubber(pico) {
  const slider = document.getElementById("scrubber-slider");
  const pillsContainer = document.getElementById("scrubber-pills");
  if (!slider || !pillsContainer || !pico.pontos_horarios) return;

  slider.max = Math.max(0, pico.pontos_horarios.length - 1);
  slider.value = 0;

  pillsContainer.innerHTML = pico.pontos_horarios.map((h, idx) => `
    <button type="button" data-hidx="${idx}"
            class="scrubber-pill-btn py-2 px-1.5 rounded-2xl text-center bg-slate-100 text-slate-700 hover:bg-slate-200 transition flex flex-col items-center">
      <span class="text-xs font-extrabold">${h.hora} ${h.is_melhor ? '★' : ''}</span>
      <span class="text-[10px] font-bold mt-0.5 flex items-center gap-1">
        <span class="inline-block w-1.5 h-1.5 rounded-full" style="background-color: ${h.badge_hex};"></span>
        ${h.score} • ${h.rotulo_curto}
      </span>
    </button>
  `).join("");

  pillsContainer.querySelectorAll(".scrubber-pill-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.hidx);
      slider.value = idx;
      atualizarHoraNoHero(idx);
    });
  });

  slider.oninput = () => atualizarHoraNoHero(Number(slider.value));
  atualizarHoraNoHero(0);
}

function renderizarCheckins(pico) {
  const lista = document.getElementById("lista-checkins");
  if (!lista || !pico) return;
  const chave = `marecerta_checkins_${pico.id}`;
  const salvos = JSON.parse(localStorage.getItem(chave) || "[]");

  const exemplos = [
    { autor: "Lucas", inicial: "L", tempo: "há 18 min", texto: "Vento lateral gostoso e mar organizado, séries fáceis de pegar" },
    { autor: "Mariana", inicial: "M", tempo: "há 45 min", texto: "Mar bem tranquilo na entrada, pouca correnteza agora" }
  ];

  const exibir = salvos.length > 0 ? salvos : exemplos;

  lista.innerHTML = exibir.map(item => `
    <div class="p-3.5 rounded-2xl bg-slate-50 border border-slate-200/80 space-y-1.5">
      <div class="flex items-center justify-between">
        <div class="flex items-center gap-2">
          <span class="w-6 h-6 rounded-full bg-slate-200 text-slate-700 font-bold flex items-center justify-center text-[11px]">${item.inicial || item.autor[0].toUpperCase()}</span>
          <strong class="text-slate-800">${item.autor}</strong>
          <span class="text-[11px] text-slate-400">• ${item.tempo}</span>
        </div>
        <span class="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-bold">Na água</span>
      </div>
      <p class="text-slate-600 leading-relaxed">${item.texto}</p>
    </div>
  `).join("");
}

function renderizarGraficos(pico) {
  if (!pico) return;
  picoAtualObj = pico;
  document.getElementById("hero-pico-label").innerText = `${pico.nome} • ${pico.cidade}`;
  document.getElementById("hero-melhor-horario").innerText = pico.melhor_horario_texto;
  document.getElementById("detalhe-nome").innerText = pico.nome;
  document.getElementById("detalhe-janela-mare").innerText = pico.melhor_horario_texto.replace("Melhor horário:", "").trim();

  inicializarScrubber(pico);
  renderizarCheckins(pico);

  // Setas direcionais com rótulos humanos ("De lado", "Pra fora", "Pra praia")
  const arrowsRow = document.getElementById("wind-arrows-row");
  if (arrowsRow && pico.pontos_horarios) {
    arrowsRow.innerHTML = pico.pontos_horarios.slice(0, 8).map(h => {
      const curto = h.vento_frase.includes("Da terra") ? "Pra fora" : (h.vento_frase.includes("Direto") ? "Pra praia" : "De lado");
      const seta = curto === "Pra fora" ? "↑" : (curto === "Pra praia" ? "←" : "→");
      return `<div><div class="font-bold text-slate-700 text-xs">${seta}</div><div class="leading-tight">${curto}</div></div>`;
    }).join("");
  }

  if (waveChartInstance) waveChartInstance.destroy();
  if (windChartInstance) windChartInstance.destroy();
  if (tideChartInstance) tideChartInstance.destroy();

  // 1. Gráfico de Barras das Ondas com Escala Humana no eixo Y
  waveChartInstance = new Chart(document.getElementById("waveChart"), {
    type: "bar",
    data: {
      labels: pico.grafico.labels,
      datasets: [{
        data: pico.grafico.ondas,
        backgroundColor: "#4FA3C7",
        borderRadius: 6,
        barPercentage: 0.65
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { font: { size: 10 } } },
        y: {
          beginAtZero: true,
          suggestedMax: 2.0,
          border: { display: false },
          ticks: {
            font: { size: 9 },
            stepSize: 0.4,
            callback: (v) => {
              if (Math.abs(v - 0.4) < 0.05) return "No joelho (0.4m)";
              if (Math.abs(v - 0.8) < 0.05) return "Na cintura (0.8m)";
              if (Math.abs(v - 1.2) < 0.05) return "No peito (1.2m)";
              if (Math.abs(v - 1.6) < 0.05) return "Na cabeça (1.8m)";
              return "";
            }
          }
        }
      }
    }
  });

  // 2. Gráfico Empilhado de Vento Constante (azul) + Trancos de Vento (laranja)
  const fator = unidadeVento === "kt" ? (1 / 1.852) : 1;
  const vSerie = pico.grafico.vento.map(v => +(v * fator).toFixed(1));
  const deltaRajada = pico.grafico.rajada.map((r, i) => +Math.max(0, (r - pico.grafico.vento[i]) * fator).toFixed(1));

  windChartInstance = new Chart(document.getElementById("windChart"), {
    type: "bar",
    data: {
      labels: pico.grafico.labels,
      datasets: [
        { label: "Vento constante", data: vSerie, backgroundColor: "#2185B8", borderRadius: 4, barPercentage: 0.65 },
        { label: "Trancos de vento", data: deltaRajada, backgroundColor: "#F59E0B", borderRadius: 4, barPercentage: 0.65 }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { stacked: true, grid: { display: false }, ticks: { font: { size: 10 } } },
        y: { stacked: true, beginAtZero: true, border: { display: false }, ticks: { display: false }, grid: { color: "#e2e8f0" } }
      }
    }
  });

  // 3. Curva Suave da Tábua de Marés
  tideChartInstance = new Chart(document.getElementById("tideChart"), {
    type: "line",
    data: {
      labels: pico.grafico.labels,
      datasets: [{
        data: pico.grafico.mare,
        borderColor: "#2185B8",
        borderWidth: 2.5,
        pointBackgroundColor: "#F59E0B",
        pointBorderColor: "#ffffff",
        pointRadius: 4,
        fill: true,
        backgroundColor: (c) => c.chart.chartArea ? criarDegradeAzul(c.chart.ctx, c.chart.chartArea) : "rgba(2, 132, 199, 0.15)",
        tension: 0.45
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { font: { size: 10 } } },
        y: { beginAtZero: true, suggestedMax: 2.6, display: false }
      }
    }
  });
}

function selecionarPico(index) {
  const pico = TOP5_DATA[index];
  if (!pico) return;
  document.querySelectorAll(".pico-card").forEach((card, i) => {
    card.className = i === index
      ? "pico-card w-full text-left p-3.5 rounded-2xl border transition flex items-center justify-between gap-3 bg-[#082F49] text-white border-[#082F49] shadow-sm"
      : "pico-card w-full text-left p-3.5 rounded-2xl border transition flex items-center justify-between gap-3 bg-slate-50/70 text-slate-800 border-slate-200/80 hover:border-sky-400";
  });
  renderizarGraficos(pico);
}

if (typeof TOP5_DATA !== "undefined" && TOP5_DATA.length > 0) renderizarGraficos(TOP5_DATA[0]);

document.querySelectorAll(".pico-card").forEach(c => c.addEventListener("click", () => selecionarPico(Number(c.dataset.index))));

document.querySelectorAll("[data-bg]").forEach(el => {
  el.style.backgroundColor = el.dataset.bg;
});

const btnKt = document.getElementById("btn-unit-kt");
const btnKmh = document.getElementById("btn-unit-kmh");
if (btnKt && btnKmh) {
  btnKt.addEventListener("click", () => {
    unidadeVento = "kt";
    btnKt.className = "px-3 py-1 rounded-lg text-xs font-bold bg-[#0284C7] text-white shadow-xs transition";
    btnKmh.className = "px-3 py-1 rounded-lg text-xs font-bold text-slate-600 hover:text-slate-900 transition";
    if (picoAtualObj) renderizarGraficos(picoAtualObj);
  });
  btnKmh.addEventListener("click", () => {
    unidadeVento = "kmh";
    btnKmh.className = "px-3 py-1 rounded-lg text-xs font-bold bg-[#0284C7] text-white shadow-xs transition";
    btnKt.className = "px-3 py-1 rounded-lg text-xs font-bold text-slate-600 hover:text-slate-900 transition";
    if (picoAtualObj) renderizarGraficos(picoAtualObj);
  });
}

const btnDetalhes = document.getElementById("btn-detalhes-tecnicos");
const gavetaDetalhes = document.getElementById("gaveta-detalhes-tecnicos");
if (btnDetalhes && gavetaDetalhes) {
  btnDetalhes.addEventListener("click", () => {
    const oculta = gavetaDetalhes.classList.toggle("hidden");
    btnDetalhes.innerHTML = oculta
      ? "<span>▼ Ver detalhes técnicos (altura, período e gráficos)</span>"
      : "<span>▲ Ocultar detalhes técnicos</span>";
    if (!oculta && picoAtualObj) renderizarGraficos(picoAtualObj);
  });
}

const btnAbrirForm = document.getElementById("btn-abrir-form-checkin");
const formCheckinBox = document.getElementById("form-checkin-box");
if (btnAbrirForm && formCheckinBox) {
  btnAbrirForm.addEventListener("click", () => formCheckinBox.classList.toggle("hidden"));
}

const btnCheckin = document.getElementById("btn-enviar-checkin");
if (btnCheckin) {
  btnCheckin.addEventListener("click", () => {
    if (!picoAtualObj) return;
    const autor = document.getElementById("checkin-autor").value.trim() || "Praticante";
    const texto = document.getElementById("checkin-texto").value.trim();
    if (!texto) return;

    const chave = `marecerta_checkins_${picoAtualObj.id}`;
    const salvos = JSON.parse(localStorage.getItem(chave) || "[]");
    salvos.unshift({ autor, inicial: autor[0].toUpperCase(), tempo: "agora mesmo", texto });
    localStorage.setItem(chave, JSON.stringify(salvos.slice(0, 10)));

    document.getElementById("checkin-texto").value = "";
    formCheckinBox.classList.add("hidden");
    renderizarCheckins(picoAtualObj);
  });
}
