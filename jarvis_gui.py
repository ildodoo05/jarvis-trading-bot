# ============================================================
# jarvis_gui.py - Interfaccia stile J.A.R.V.I.S. (Iron Man)
#
# Pannello di controllo scuro con accenti ciano e reattore animato:
#   - prezzo BTC/USDT e medie mobili in tempo reale (dati Binance)
#   - portafoglio paper: saldo, profitto/perdita, operazioni, % vincenti
#   - pulsanti: AVVIA PAPER, FERMA, BACKTEST, apri trades.csv
#   - registro messaggi in basso
#
# SICUREZZA: questa interfaccia fa SOLO paper trading (simulazione).
# Non esiste nessun pulsante "live" e non vengono mai usate chiavi API:
# anche se in config.yaml fosse scritto mode: "live", qui si forza paper.
#
# Il bot vero resta bot.py: questa finestra lo comanda in un thread
# separato usando le sue stesse funzioni (stesse regole di rischio).
# ============================================================

import logging
import math
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox

import bot
from strategy import calcola_sma, valuta_segnale

try:
    import winsound  # suono breve quando avviene un trade (solo Windows)
except ImportError:  # pragma: no cover
    winsound = None

# --- Colori stile Jarvis ---
SFONDO = "#020610"        # nero-blu profondissimo
PANNELLO = "#06121f"      # pannelli
BORDO = "#0e4d64"         # bordo dei pannelli
CIANO = "#00e5ff"         # ciano principale
CIANO_CHIARO = "#9df6ff"
CIANO_DEBOLE = "#3d7f99"
AMBRA = "#ffb000"         # avvisi / badges
ROSSO = "#ff4757"         # stop / blocchi
VERDE = "#2ee6a8"         # ok / profitti


def calcola_dati_mercato(chiusure_chiuse, periodo_veloce, periodo_lento):
    """Da una lista di chiusure delle candele calcola i valori da mostrare.
    Funzione pura (niente schermo): si può provare da sola nei test.
    Restituisce anche le serie storiche per grafico e ragionamento."""
    serie_veloce = calcola_sma(chiusure_chiuse, periodo_veloce)
    serie_lenta = calcola_sma(chiusure_chiuse, periodo_lento)
    sma_v = serie_veloce[-1] if serie_veloce else None
    sma_l = serie_lenta[-1] if serie_lenta else None
    segnale = valuta_segnale(chiusure_chiuse, periodo_veloce, periodo_lento)
    distanza = None
    if sma_v is not None and sma_l not in (None, 0):
        distanza = (sma_v - sma_l) / sma_l * 100
    # Storico della distanza % tra le due medie (per dire se si avvicinano)
    gap_serie = []
    for v, l in zip(serie_veloce, serie_lenta):
        gap_serie.append((v - l) / l * 100 if v is not None and l else None)
    return {
        "sma_veloce": sma_v,
        "sma_lenta": sma_l,
        "segnale": segnale,
        "distanza_pct": distanza,
        "chiusure": list(chiusure_chiuse),
        "serie_veloce": serie_veloce,
        "serie_lenta": serie_lenta,
        "gap_serie": gap_serie,
    }


def minuti_candela(timeframe):
    """Converte un formato ccxt ('15m', '1h', '4h', '1d') in minuti."""
    tf = str(timeframe or "1h").strip().lower()
    try:
        numero = int(tf[:-1])
    except (ValueError, IndexError):
        return 60
    if tf.endswith("m"):
        return numero
    if tf.endswith("h"):
        return numero * 60
    if tf.endswith("d"):
        return numero * 1440
    return 60


def genera_pensieri(sma_v, sma_l, gap_pct, gap_serie, segnale, prezzo,
                    in_posizione, quantita, ingresso, stop_loss, take_profit,
                    valore_portafoglio, config):
    """Trasforma i numeri in frasi semplici: cosa pensa il bot ora e
    qual è il prossimo trade più probabile SECONDO LE SUE REGOLE.

    Attenzione alle parole: non è una previsione del mercato. È lo
    scenario che scatterà se i prezzi si muovono come ci si aspetta
    dalla regola (incrocio / stop loss / take profit). Funzione pura.
    """
    veloce = config["sma_fast"]
    lenta = config["sma_slow"]

    # --- Le due medie si stanno avvicinando? (ultime 10 ore) ---
    ore_stimate = None
    si_avvicinano = False
    if gap_serie and len(gap_serie) >= 11 and gap_pct is not None:
        gap_prima = gap_serie[-11]
        if gap_prima is not None:
            avvicinamento = abs(gap_prima) - abs(gap_pct)  # >0 = si avvicinano
            if avvicinamento > 0:
                si_avvicinano = True
                velocita = avvicinamento / 10  # % per candela, indicativo
                if velocita > 0:
                    candele_stimate = abs(gap_pct) / velocita
                    # Da numero di candele a tempo reale (es. 15m -> minuti)
                    ore_stimate = candele_stimate * minuti_candela(config.get("timeframe")) / 60
    if ore_stimate is None:
        forza = "BASSA"
    elif ore_stimate < 12:
        forza = "ALTA - incrocio vicino, se continua così"
    elif ore_stimate < 48:
        forza = "MEDIA"
    else:
        forza = "BASSA"

    if sma_v is None or sma_l is None or prezzo is None:
        return {"pensiero": "Sto ancora raccogliendo i dati di mercato...",
                "prossimo": "In attesa dei primi dati.",
                "forza": forza}

    sopra = sma_v > sma_l
    budget = valore_portafoglio * config["max_position_pct"] / 100

    if not in_posizione:
        # --- Nessuna posizione: sto pensando se comprare ---
        if sopra:
            riga_trend = (f"La media veloce (SMA {veloce}: {sma_v:,.0f}) è SOPRA "
                          f"quella lenta (SMA {lenta}: {sma_l:,.0f}) del {abs(gap_pct):.2f}%.")
        else:
            riga_trend = (f"La media veloce (SMA {veloce}: {sma_v:,.0f}) è SOTTO "
                          f"quella lenta (SMA {lenta}: {sma_l:,.0f}) del {abs(gap_pct):.2f}%.")
        if segnale == "BUY":
            decisione = "È appena scattato l'incrocio di acquisto: compro adesso."
        elif sopra:
            decisione = ("Il trend è buono, ma compro SOLO nel momento esatto "
                         "dell'incrocio: per ora aspetto.")
        else:
            decisione = ("Trend debole: NON compro. Aspetto che la media veloce "
                         "incroci verso l'alto quella lenta.")
        avvic = ""
        if si_avvicinano and ore_stimate is not None and ore_stimate < 500:
            direzione = "in giù (verso un segnale di vendita)" if sopra else "in su (verso un segnale di acquisto)"
            tempo = f"~{ore_stimate * 60:.0f} minuti" if ore_stimate < 1 else f"~{ore_stimate:.0f} ore"
            avvic = (f"\nLe medie si stanno avvicinando: incrocio {direzione} "
                     f"possibile tra {tempo} se continua così (indicativo).")
        pensiero = riga_trend + "\n" + decisione + avvic

        quantita_prevista = budget / prezzo if prezzo else 0
        sl = prezzo * (1 - config["stop_loss_pct"] / 100)
        tp = prezzo * (1 + config["take_profit_pct"] / 100)
        if segnale == "BUY":
            azione = "COMPRA ADESSO (l'incrocio è appena scattato)"
        elif sopra:
            azione = "ASPETTA (trend già sopra: comprerà solo a un nuovo incrocio in su)"
        else:
            azione = "COMPRA solo se la media veloce incrocia verso l'alto"
        prossimo = (
            f"Nome: BTC/USDT  •  Azione probabile: {azione}\n"
            f"Prezzo adesso: {prezzo:,.2f} USDT  •  Importo previsto: {budget:,.2f} USDT (max {config['max_position_pct']}%)\n"
            f"Quantità stimata: {quantita_prevista:.6f} BTC\n"
            f"Se compra: stop loss {sl:,.2f} (-{config['stop_loss_pct']}%)  •  take profit {tp:,.2f} (+{config['take_profit_pct']}%)\n"
            f"Rischio massimo di questa operazione: ~{budget * config['stop_loss_pct'] / 100:,.2f} USDT")
    else:
        # --- Posizione aperta: sto pensando quando vendere ---
        var_pct = (prezzo - ingresso) / ingresso * 100 if ingresso else 0
        dist_sl = (prezzo - stop_loss) / prezzo * 100 if prezzo else 0
        dist_tp = (take_profit - prezzo) / prezzo * 100 if prezzo else 0
        pensiero = (
            f"Ho comprato {quantita:.6f} BTC a {ingresso:,.2f} USDT.\n"
            f"Ora il prezzo è {prezzo:,.2f} ({var_pct:+.2f}%).\n"
            f"Tengo la posizione: vendo solo se tocca stop loss "
            f"({stop_loss:,.2f}, manca il {dist_sl:.2f}%) o take profit "
            f"({take_profit:,.2f}, manca il {dist_tp:.2f}%), "
            f"oppure se la media veloce incrocia in giù.")
        if segnale == "SELL":
            pensiero += "\nAttenzione: è scattato l'incrocio di vendita, chiudo adesso."
        quantita_valore = quantita * prezzo
        prossimo = (
            f"Nome: BTC/USDT  •  Azione probabile: VENDO la posizione aperta\n"
            f"Quantità: {quantita:.6f} BTC (vale ~{quantita_valore:,.2f} USDT)\n"
            f"Vendo se: prezzo a {take_profit:,.2f} (take profit) oppure a {stop_loss:,.2f} (stop loss) o incrocio in giù")

    return {"pensiero": pensiero, "prossimo": prossimo, "forza": forza}


class CodaLog(logging.Handler):
    """Collega i messaggi del bot (bot.log) alla finestra: li mette
    in una coda che l'interfaccia legge e stampa nel pannello messaggi."""

    def __init__(self, coda):
        super().__init__(level=logging.INFO)
        self.coda = coda

    def emit(self, record):
        self.coda.put(self.format(record))


class FinestraJarvis:
    def __init__(self, radice):
        self.radice = radice
        self.config = bot.carica_config()
        self.config["mode"] = "paper"  # l'interfaccia è SOLO simulazione

        self.coda_log = queue.Queue()
        logging.getLogger("bot").addHandler(CodaLog(self.coda_log))

        self.stop_event = threading.Event()
        self.thread_bot = None
        self.thread_backtest = None
        self.portafoglio = None
        self.stato = {
            "prezzo": None, "sma_veloce": None, "sma_lenta": None,
            "segnale": None, "distanza_pct": None,
            "prossimo_controllo": None, "bloccato": False,
            "chiusure": [], "serie_veloce": [], "serie_lenta": [], "gap_serie": [],
        }
        self.angolo = 0
        # Per accorgersi dei trade e mostrarli in grande a schermo
        self._qty_prima = 0.0
        self._profitto_prima = 0.0
        self._timer_banner = None
        self._contatore_grafico = 0
        self.storico_trade = []  # testi degli ultimi trade di questa sessione

        self.crea_interfaccia()
        self.aggiorna_schermo()
        self.anima_reattore()

        # Primo aggiornamento dei dati di mercato (sola lettura, pubbliche)
        threading.Thread(target=self.aggiorna_dati_iniziali, daemon=True).start()
        self.log_grafico("Sistema avviato. Premi AVVIA PAPER per iniziare la simulazione.")

    # --------------------------------------------------
    # Costruzione della finestra
    # --------------------------------------------------

    def crea_interfaccia(self):
        r = self.radice
        r.title("J.A.R.V.I.S. - Trading Console (PAPER)")
        r.configure(bg=SFONDO)
        r.geometry("1220x1020+8+8")
        r.minsize(1000, 820)
        try:
            r.state("zoomed")  # a tutto schermo: si vede anche il registro in basso
        except tk.TclError:
            pass

        # --- Intestazione ---
        intest = tk.Frame(r, bg=SFONDO)
        intest.pack(fill="x", padx=16, pady=(12, 4))
        tk.Label(intest, text="J.A.R.V.I.S.", font=("Consolas", 26, "bold"),
                 fg=CIANO, bg=SFONDO).pack(side="left")
        tk.Label(intest, text="JUST A RATHER VERY INTELLIGENT SYSTEM  •  TRADING CONSOLE",
                 font=("Consolas", 10), fg=CIANO_DEBOLE, bg=SFONDO).pack(side="left", padx=14, pady=8)
        tk.Label(intest, text=" PAPER • SOLO SIMULAZIONE ", font=("Consolas", 11, "bold"),
                 fg=AMBRA, bg="#2a1c00", bd=1, relief="solid").pack(side="right", pady=4)

        # --- Zona centrale: pannello sinistro | reattore | pannello destro ---
        centro = tk.Frame(r, bg=SFONDO)
        centro.pack(fill="x", padx=16, pady=6)

        self.pannello_sinistro = self.crea_pannello(centro, "ANALISI MERCATO")
        self.pannello_sinistro.pack(side="left", fill="both", expand=True, padx=(0, 8))

        self.tela = tk.Canvas(centro, width=250, height=250, bg=SFONDO,
                              highlightthickness=0)
        self.tela.pack(side="left", padx=4)

        self.pannello_destro = self.crea_pannello(centro, "PORTAFOGLIO PAPER")
        self.pannello_destro.pack(side="right", fill="both", expand=True, padx=(8, 0))

        # Valori del pannello sinistro (dentro il contenuto del riquadro)
        ps = self.pannello_sinistro.piano
        self.val_prezzo = self.riga_valore(ps, "PREZZO BTC/USDT", 15, CIANO_CHIARO)
        self.val_sma_v = self.riga_valore(ps, f"SMA {self.config['sma_fast']}", 12)
        self.val_sma_l = self.riga_valore(ps, f"SMA {self.config['sma_slow']}", 12)
        self.val_segnale = self.riga_valore(ps, "SEGNALE", 12, AMBRA)
        self.val_distanza = self.riga_valore(ps, "DISTANZA TRA MEDIE", 12)
        self.val_trend = self.riga_valore(ps, "TREND", 12)
        self.val_conto = self.riga_valore(ps, "PROSSIMO CONTROLLO BOT", 12, CIANO_DEBOLE)

        # Valori del pannello destro
        pd = self.pannello_destro.piano
        self.val_saldo = self.riga_valore(pd, "SALDO TOTALE (USDT)", 15, CIANO_CHIARO)
        self.val_pnl = self.riga_valore(pd, "PROFITTO / PERDITA", 12)
        self.val_num = self.riga_valore(pd, "OPERAZIONI CHIUSE", 12)
        self.val_vinte = self.riga_valore(pd, "% OPERAZIONI VINCENTI", 12)
        self.val_posizione = self.riga_valore(pd, "POSIZIONE APERTA", 11, AMBRA)
        self.val_ultimo_trade = self.riga_valore(pd, "ULTIMO TRADE", 10, CIANO_CHIARO)
        self.val_rischio = self.riga_valore(
            pd, "RISCHIO",
            10, CIANO_DEBOLE)
        self.val_rischio.config(
            text=f"SL -{self.config['stop_loss_pct']}%  •  TP +{self.config['take_profit_pct']}%  •  "
                 f"max {self.config['max_position_pct']}%/operazione\n"
                 f"Blocco perdita giornaliera: -{self.config['max_daily_loss_pct']}%")

        # Stato del sistema sotto il reattore
        self.etichetta_stato = tk.Label(r, text="SISTEMA IN ATTESA", font=("Consolas", 13, "bold"),
                                         fg=CIANO, bg=SFONDO)
        self.etichetta_stato.pack(pady=(2, 2))

        # --- Banner grande: si accende quando avviene un trade ---
        self.banner_trade = tk.Label(r, text="", font=("Consolas", 14, "bold"),
                                     fg=SFONDO, bg=SFONDO, pady=3)
        self.banner_trade.pack(fill="x", padx=16, pady=(0, 4))

        # --- Cosa pensa + prossimo trade probabile, in chiaro ---
        riga_info = tk.Frame(r, bg=SFONDO)
        riga_info.pack(fill="x", padx=16, pady=4)
        pannello_pensieri = self.crea_pannello(riga_info, "COSA STA PENSANDO JARVIS")
        pannello_pensieri.pack(side="left", fill="both", expand=True, padx=(0, 8))
        self.txt_pensiero = tk.Label(
            pannello_pensieri.piano, text="In attesa dei dati di mercato...",
            font=("Consolas", 10), fg=CIANO_CHIARO, bg=PANNELLO,
            justify="left", anchor="w", wraplength=760)
        self.txt_pensiero.pack(fill="both", expand=True, pady=2)
        self.val_forza = tk.Label(
            pannello_pensieri.piano, text="",
            font=("Consolas", 10, "bold"), fg=AMBRA, bg=PANNELLO, justify="left")
        self.val_forza.pack(anchor="w", pady=(4, 0))

        pannello_prossimo = self.crea_pannello(riga_info, "PROSSIMO TRADE PIÙ PROBABILE (secondo le regole)")
        pannello_prossimo.pack(side="right", fill="both", expand=True, padx=(8, 0))
        self.txt_prossimo = tk.Label(
            pannello_prossimo.piano, text="In attesa dei dati di mercato...",
            font=("Consolas", 10), fg=CIANO_CHIARO, bg=PANNELLO,
            justify="left", anchor="w", wraplength=760)
        self.txt_prossimo.pack(fill="both", expand=True, pady=2)

        # --- Grafico: prezzo + le due medie mobili ---
        pannello_grafico = self.crea_pannello(r, "GRAFICO - PREZZO (ciano) • MEDIA VELOCE (ambra) • MEDIA LENTA (verde)")
        pannello_grafico.pack(fill="x", padx=16, pady=4)
        self.grafico = tk.Canvas(pannello_grafico.piano, height=92, bg="#010409",
                                 highlightthickness=0)
        self.grafico.pack(fill="x", pady=2)

        # --- Pulsanti ---
        pulsanti = tk.Frame(r, bg=SFONDO)
        pulsanti.pack(pady=4)
        stile = {"font": ("Consolas", 12, "bold"), "bd": 1, "relief": "solid",
                 "activebackground": "#0a2e3d", "cursor": "hand2", "padx": 14, "pady": 7}
        self.btn_avvia = tk.Button(pulsanti, text="▶  AVVIA PAPER", fg=SFONDO, bg=CIANO,
                                   activeforeground=SFONDO, command=self.avvia_bot, **stile)
        self.btn_avvia.pack(side="left", padx=6)
        self.btn_ferma = tk.Button(pulsanti, text="■  FERMA", fg=ROSSO, bg=SFONDO,
                                   command=self.ferma_bot, state="disabled", **stile)
        self.btn_ferma.pack(side="left", padx=6)
        self.btn_backtest = tk.Button(pulsanti, text="BACKTEST 6 MESI", fg=CIANO,
                                      bg=SFONDO, command=self.avvia_backtest, **stile)
        self.btn_backtest.pack(side="left", padx=6)
        tk.Button(pulsanti, text="APRI trades.csv", fg=CIANO_DEBOLE, bg=SFONDO,
                  command=self.apri_trades, **stile).pack(side="left", padx=6)

        # --- Registro messaggi ---
        reg = self.crea_pannello(r, "REGISTRO MESSAGGI")
        reg.pack(fill="both", expand=True, padx=16, pady=(8, 4))
        self.testo_log = tk.Text(reg.piano, bg="#010409", fg="#7df9ff", font=("Consolas", 10),
                                 bd=0, highlightthickness=0, state="disabled", wrap="word",
                                 height=4)
        # Stili speciali: i trade si vedono lontani
        self.testo_log.tag_configure("trade_ok", foreground=VERDE, font=("Consolas", 11, "bold"),
                                     background="#06301e")
        self.testo_log.tag_configure("trade_ko", foreground=ROSSO, font=("Consolas", 11, "bold"),
                                     background="#330a12")
        barra_log = tk.Scrollbar(reg.piano, command=self.testo_log.yview)
        self.testo_log.config(yscrollcommand=barra_log.set)
        self.testo_log.pack(side="left", fill="both", expand=True)
        barra_log.pack(side="right", fill="y")

        # --- Avviso legale in fondo ---
        tk.Label(r, text="Solo simulazione con soldi finti: nessun ordine reale viene mai inviato da questa finestra. "
                         "I risultati passati non garantiscono guadagni futuri. Non è consulenza finanziaria.",
                 font=("Consolas", 8), fg=CIANO_DEBOLE, bg=SFONDO, wraplength=1900, justify="center"
                 ).pack(pady=(1, 6))

        r.protocol("WM_DELETE_WINDOW", self.chiudi_finestra)

    def crea_pannello(self, padre, titolo):
        """Crea un riquadro con bordo ciano e titolo in alto.
        Restituisce la cornice; il contenuto va in cornice.piano."""
        cornice = tk.Frame(padre, bg=PANNELLO, bd=1, relief="solid",
                           highlightbackground=BORDO, highlightthickness=1)
        piano = tk.Frame(cornice, bg=PANNELLO)
        piano.pack(fill="both", expand=True, padx=12, pady=(4, 6))
        etichetta = tk.Label(piano, text=f"◆  {titolo}", font=("Consolas", 11, "bold"),
                             fg=CIANO, bg=PANNELLO)
        etichetta.pack(anchor="w", pady=(1, 4))
        cornice.piano = piano  # dove mettere etichette e valori
        return cornice

    def riga_valore(self, pannello, titolo, dimensione=12, colore=CIANO):
        """Riga 'etichetta piccola + valore grande'. Restituisce l'etichetta del valore."""
        tk.Label(pannello, text=titolo, font=("Consolas", 9), fg=CIANO_DEBOLE,
                 bg=PANNELLO).pack(anchor="w", pady=(1, 0))
        valore = tk.Label(pannello, text="—", font=("Consolas", dimensione, "bold"),
                          fg=colore, bg=PANNELLO)
        valore.pack(anchor="w")
        return valore

    # --------------------------------------------------
    # Reattore animato (solo disegni sul Canvas)
    # --------------------------------------------------

    def anima_reattore(self):
        self.angolo = (self.angolo + 2) % 360
        self.disegna_reattore(self.angolo)
        self.radice.after(50, self.anima_reattore)

    def disegna_reattore(self, angolo):
        t = self.tela
        t.delete("all")
        larghezza = t.winfo_width() or 250
        altezza = t.winfo_height() or 250
        cx, cy = larghezza / 2, altezza / 2
        scala = min(larghezza, altezza) / 330.0  # disegno base 330px, adattato

        def R(r):
            return r * scala

        def arco(r, inizio, estensione, colore, larghezza_linea):
            r = R(r)
            t.create_arc(cx - r, cy - r, cx + r, cy + r, start=inizio,
                         extent=estensione, style="arc", outline=colore, width=larghezza_linea)

        def cerchio(r, colore, larghezza_linea=2):
            r = R(r)
            t.create_oval(cx - r, cy - r, cx + r, cy + r, outline=colore, width=larghezza_linea)

        # Anelli esterni che ruotano in direzioni opposte
        cerchio(150, BORDO, 2)
        for i in range(12):  # tacche intorno al reattore
            a = math.radians(angolo * 0.5 + i * 30)
            x1, y1 = cx + R(138) * math.cos(a), cy + R(138) * math.sin(a)
            x2, y2 = cx + R(150) * math.cos(a), cy + R(150) * math.sin(a)
            t.create_line(x1, y1, x2, y2, fill=CIANO_DEBOLE, width=2)
        arco(122, angolo, 100, CIANO, 5)
        arco(122, angolo + 180, 100, CIANO, 5)
        arco(105, -angolo, 70, CIANO_CHIARO, 3)
        arco(105, -angolo + 160, 140, CIANO_DEBOLE, 3)
        cerchio(88, CIANO, 3)
        arco(72, angolo * 2, 90, AMBRA, 3)
        arco(72, angolo * 2 + 180, 90, AMBRA, 3)

        # Palline orbitali
        for i, r in enumerate((122, 105)):
            a = math.radians(angolo * (2 if i == 0 else -1) + i * 90)
            x, y = cx + R(r) * math.cos(a), cy + R(r) * math.sin(a)
            t.create_oval(x - 5, y - 5, x + 5, y + 5, fill=CIANO_CHIARO, outline="")

        # Nucleo che pulsa
        impulso = 5 * (0.5 + 0.5 * math.sin(math.radians(angolo * 3)))
        for r, col in ((46, "#05303d"), (38, "#076178"), (30 + impulso, CIANO), (20 + impulso, CIANO_CHIARO)):
            rr = R(r)
            t.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, fill=col, outline="")

        # Testo "BTC" al centro basso del reattore
        t.create_text(cx, cy + R(58), text="BTC / USDT", fill=CIANO_DEBOLE,
                      font=("Consolas", 10, "bold"))

    # --------------------------------------------------
    # Dati di mercato (lettura pubblica, thread separato)
    # --------------------------------------------------

    def aggiorna_dati_iniziali(self):
        """Prima lettura dei prezzi appena aperta la finestra."""
        try:
            exchange = bot.crea_exchange(self.config, "paper")
            self.aggiorna_prezzi(exchange)
        except Exception as e:
            self.coda_log.put(f"Avviso avvio: {e}")

    def aggiorna_prezzi(self, exchange):
        """Scarica prezzo e medie e li salva nello stato condiviso."""
        ticker = exchange.fetch_ticker(self.config["symbol"])
        self.stato["prezzo"] = float(ticker["last"])
        candele = exchange.fetch_ohlcv(self.config["symbol"], self.config["timeframe"],
                                       limit=self.config["ohlcv_limit"])
        chiuse = [float(c[4]) for c in candele[:-1]]
        dati = calcola_dati_mercato(chiuse, self.config["sma_fast"], self.config["sma_slow"])
        self.stato.update(dati)

    # --------------------------------------------------
    # Giro del bot in background (thread)
    # --------------------------------------------------

    def avvia_bot(self):
        if self.thread_bot and self.thread_bot.is_alive():
            return
        self.stop_event.clear()
        self.stato["bloccato"] = False
        self.portafoglio = bot.Portafoglio(self.config["initial_balance_usdt"])
        self._qty_prima = 0.0       # azzera il rilevatore di trade
        self._profitto_prima = 0.0
        self.btn_avvia.config(state="disabled")
        self.btn_ferma.config(state="normal")
        self.thread_bot = threading.Thread(target=self.gira_bot, daemon=True)
        self.thread_bot.start()

    def ferma_bot(self):
        self.stop_event.set()
        self.btn_ferma.config(state="disabled")

    def gira_bot(self):
        """Il ciclo vero e proprio: usa bot.ciclo (regole identiche alla
        versione da terminale) e tra un controllo e l'altro aggiorna
        il prezzo mostrato ogni 10 secondi."""
        exchange = bot.crea_exchange(self.config, "paper")
        log = logging.getLogger("bot")
        log.info("Bot PAPER avviato dall'interfaccia (simulazione, soldi finti).")
        while not self.stop_event.is_set():
            try:
                continua = bot.ciclo(self.portafoglio, exchange, self.config, "paper")
                self.aggiorna_prezzi(exchange)
                if not continua:
                    self.stato["bloccato"] = True
                    log.error("Bot fermato: blocco perdita giornaliera raggiunto.")
                    break
            except Exception as e:
                # Rete caduta o errore API: registriamo e riproviamo, niente crash
                log.error(f"Errore nel giro (il bot continua): {e}")

            # Attesa fino al prossimo controllo, aggiornando il prezzo
            secondi = int(self.config["loop_seconds"])
            for _ in range(secondi):
                if self.stop_event.is_set():
                    break
                self.stato["prossimo_controllo"] = secondi
                # Ogni 10 secondi rinfreschiamo prezzo e medie a schermo
                if secondi % 10 == 0:
                    try:
                        self.aggiorna_prezzi(exchange)
                    except Exception:
                        pass
                self.stop_event.wait(1)
                secondi -= 1
        log.info("Bot PAPER fermato.")
        self.radice.after(0, self.bot_terminato)

    def bot_terminato(self):
        self.btn_avvia.config(state="normal")
        self.btn_ferma.config(state="disabled")
        self.stato["prossimo_controllo"] = None

    def chiudi_finestra(self):
        self.stop_event.set()
        self.radice.destroy()

    # --------------------------------------------------
    # Backtest (stesso thread di sfondo)
    # --------------------------------------------------

    def avvia_backtest(self):
        if self.thread_backtest and self.thread_backtest.is_alive():
            return
        self.btn_backtest.config(state="disabled")
        self.log_grafico("Backtest avviato: scarico gli ultimi 6 mesi da Binance...")
        self.thread_backtest = threading.Thread(target=self.gira_backtest, daemon=True)
        self.thread_backtest.start()

    def gira_backtest(self):
        import io
        from contextlib import redirect_stdout
        import backtest as modulo_backtest
        buffer = io.StringIO()
        try:
            with redirect_stdout(buffer):
                modulo_backtest.main()
            for riga in buffer.getvalue().splitlines():
                if riga.strip():
                    self.coda_log.put(f"[BACKTEST] {riga}")
        except Exception as e:
            self.coda_log.put(f"[BACKTEST] Errore: {e}")
        self.radice.after(0, lambda: self.btn_backtest.config(state="normal"))

    def apri_trades(self):
        percorso = os.path.join(bot.CARTELLA, "trades.csv")
        if os.path.exists(percorso):
            os.startfile(percorso)  # lo apre con Excel/Blocco note
        else:
            messagebox.showinfo("Nessuna operazione",
                                "Il file trades.csv verrà creato alla prima operazione del bot paper.")

    # --------------------------------------------------
    # Aggiornamento schermo (ogni 200 ms, solo thread grafico)
    # --------------------------------------------------

    def aggiorna_schermo(self):
        # Messaggi in arrivo dal bot/backtest
        while True:
            try:
                messaggio = self.coda_log.get_nowait()
            except queue.Empty:
                break
            self.log_grafico(messaggio)

        s = self.stato
        p = self.portafoglio

        if s["prezzo"]:
            self.val_prezzo.config(text=f"{s['prezzo']:,.2f} USDT")
        if s["sma_veloce"]:
            self.val_sma_v.config(text=f"{s['sma_veloce']:,.2f}")
        if s["sma_lenta"]:
            self.val_sma_l.config(text=f"{s['sma_lenta']:,.2f}")
        if s["distanza_pct"] is not None:
            segno = "+" if s["distanza_pct"] >= 0 else ""
            self.val_distanza.config(text=f"{segno}{s['distanza_pct']:.2f}%")
        if s["sma_veloce"] and s["sma_lenta"]:
            sopra = s["sma_veloce"] > s["sma_lenta"]
            self.val_trend.config(
                text="SOPRA la media lenta" if sopra else "SOTTO la media lenta",
                fg=VERDE if sopra else ROSSO)

        testo_segnale = {"BUY": "INCROCIO DI ACQUISTO", "SELL": "INCROCIO DI VENDITA"}.get(
            s["segnale"], "NESSUN SEGNALE")
        self.val_segnale.config(text=testo_segnale,
                                fg={ "BUY": VERDE, "SELL": ROSSO }.get(s["segnale"], AMBRA))

        if s["prossimo_controllo"] is not None:
            self.val_conto.config(text=f"tra {s['prossimo_controllo']} s")
        else:
            self.val_conto.config(text="—")

        # Portafoglio
        if p is not None:
            prezzo = s["prezzo"] or 0.0
            self.val_saldo.config(text=f"{p.valore_totale(prezzo):,.2f} USDT")
            self.val_pnl.config(text=f"{p.profitto_totale:+,.2f} USDT",
                                fg=VERDE if p.profitto_totale >= 0 else ROSSO)
            self.val_num.config(text=str(p.operazioni_chiuse))
            pct = (p.operazioni_vincenti / p.operazioni_chiuse * 100) if p.operazioni_chiuse else 0.0
            self.val_vinte.config(text=f"{pct:.1f}%")
            if p.quantita > 0:
                self.val_posizione.config(
                    text=f"{p.quantita:.6f} BTC @ {p.prezzo_ingresso:,.2f}\n"
                         f"SL {p.stop_loss:,.2f} • TP {p.take_profit:,.2f}", fg=AMBRA)
            else:
                self.val_posizione.config(text="NESSUNA", fg=CIANO_DEBOLE)

            # --- Un trade è appena avvenuto? Lo mostriamo in grande ---
            if self._qty_prima == 0 and p.quantita > 0:
                self.mostra_trade(
                    f"TRADE ESEGUITO: ACQUISTO PAPER di {p.quantita:.6f} BTC a "
                    f"{p.prezzo_ingresso:,.2f} USDT (stop loss {p.stop_loss:,.2f} • "
                    f"take profit {p.take_profit:,.2f})", True,
                    f"COMPRA {p.quantita:.6f} BTC @ {p.prezzo_ingresso:,.2f}")
            elif self._qty_prima > 0 and p.quantita == 0:
                delta = p.profitto_totale - self._profitto_prima
                self.mostra_trade(
                    f"TRADE CHIUSO: VENDITA PAPER completata, "
                    f"profitto/perdita di questa operazione {delta:+,.2f} USDT",
                    delta >= 0,
                    f"VENDITA chiusa: {delta:+,.2f} USDT")
            self._qty_prima = p.quantita
            self._profitto_prima = p.profitto_totale

            # --- Cosa pensa Jarvis + prossimo trade probabile ---
            pensieri = genera_pensieri(
                s["sma_veloce"], s["sma_lenta"], s["distanza_pct"], s["gap_serie"],
                s["segnale"], s["prezzo"] or None,
                p.quantita > 0, p.quantita, p.prezzo_ingresso or 0,
                p.stop_loss or 0, p.take_profit or 0,
                p.valore_totale(prezzo), self.config)
            self.txt_pensiero.config(text=pensieri["pensiero"])
            self.txt_prossimo.config(text=pensieri["prossimo"])
            self.val_forza.config(text=f"Avvicinamento all'incrocio: {pensieri['forza']}")
        else:
            self.val_saldo.config(text=f"{self.config['initial_balance_usdt']:,.2f} USDT")
            # Anche prima di avviare il bot, Jarvis mostra già cosa pensa
            pensieri = genera_pensieri(
                s["sma_veloce"], s["sma_lenta"], s["distanza_pct"], s["gap_serie"],
                s["segnale"], s["prezzo"] or None,
                False, 0.0, 0.0, 0.0, 0.0,
                float(self.config["initial_balance_usdt"]), self.config)
            self.txt_pensiero.config(text=pensieri["pensiero"])
            self.txt_prossimo.config(text=pensieri["prossimo"])
            self.val_forza.config(text=f"Avvicinamento all'incrocio: {pensieri['forza']}")

        # Grafico ridisegnato solo ogni tanto (ogni ~2 secondi)
        self._contatore_grafico += 1
        if self._contatore_grafico % 10 == 0 and s["chiusure"]:
            self.disegna_grafico()

        # Stato generale
        in_esecuzione = self.thread_bot is not None and self.thread_bot.is_alive()
        if s["bloccato"]:
            self.etichetta_stato.config(text="■ BLOCCO PERDITA GIORNALIERA RAGGIUNTO", fg=ROSSO)
        elif in_esecuzione:
            self.etichetta_stato.config(text="● BOT PAPER IN ESECUZIONE", fg=VERDE)
        elif self.thread_backtest and self.thread_backtest.is_alive():
            self.etichetta_stato.config(text="● BACKTEST IN CORSO...", fg=AMBRA)
        else:
            self.etichetta_stato.config(text="SISTEMA IN ATTESA", fg=CIANO)

        self.radice.after(200, self.aggiorna_schermo)

    def mostra_trade(self, testo, positivo, breve):
        """Avviso ben visibile per un trade appena avvenuto: banner
        colorato a tutto schermo per 30 secondi, riga evidenziata nel
        registro, suono breve e aggiornamento 'ULTIMO TRADE'."""
        colore = VERDE if positivo else ROSSO
        self.banner_trade.config(text="◆  " + testo + "  ◆", fg=SFONDO, bg=colore)
        if self._timer_banner is not None:
            try:
                self.radice.after_cancel(self._timer_banner)
            except Exception:
                pass
        self._timer_banner = self.radice.after(
            30000, lambda: self.banner_trade.config(text="", bg=SFONDO))
        self.log_grafico(">>> " + testo.upper(),
                         tag="trade_ok" if positivo else "trade_ko")
        self.storico_trade.append(breve)
        self.val_ultimo_trade.config(text=breve, fg=colore)
        if winsound is not None:
            try:
                winsound.Beep(880 if positivo else 440, 250)
            except Exception:
                pass

    def disegna_grafico(self):
        """Grafico semplice: prezzo (ciano), media veloce (ambra),
        media lenta (verde) delle ultime 100 candele."""
        t = self.grafico
        larghezza = max(300, t.winfo_width())
        altezza = max(80, t.winfo_height())
        t.delete("all")
        chiusure = self.stato["chiusure"][-100:]
        if len(chiusure) < 2:
            return
        serie_v = self.stato["serie_veloce"][-100:]
        serie_l = self.stato["serie_lenta"][-100:]
        valori = [v for v in chiusure + [x for x in serie_v + serie_l if x] if v]
        minimo, massimo = min(valori), max(valori)
        margine = (massimo - minimo) * 0.08 or 1.0
        minimo -= margine
        massimo += margine

        def xy(indice, valore):
            x = 70 + indice * (larghezza - 90) / max(1, len(chiusure) - 1)
            y = 12 + (massimo - valore) / (massimo - minimo) * (altezza - 30)
            return x, y

        # Griglia orizzontale con prezzi ai lati
        for frazione in (0.0, 0.5, 1.0):
            prezzo_riga = minimo + frazione * (massimo - minimo)
            y = xy(0, prezzo_riga)[1]
            t.create_line(65, y, larghezza - 15, y, fill="#0a2432", width=1)
            t.create_text(62, y, text=f"{prezzo_riga:,.0f}", fill=CIANO_DEBOLE,
                          font=("Consolas", 8), anchor="e")

        def linea(serie, colore):
            punti = []
            for i, v in enumerate(serie):
                if v is not None:
                    punti.extend(xy(i, v))
            if len(punti) >= 4:
                t.create_line(punti, fill=colore, width=2, smooth=True)

        linea(chiusure, CIANO)
        linea(serie_v, AMBRA)
        linea(serie_l, VERDE)

        # Ultimo prezzo: pallino e numero in grande
        x, y = xy(len(chiusure) - 1, chiusure[-1])
        t.create_oval(x - 4, y - 4, x + 4, y + 4, fill=CIANO_CHIARO, outline="")
        t.create_text(larghezza - 18, 12, anchor="e",
                      text=f"{chiusure[-1]:,.0f} USDT",
                      fill=CIANO_CHIARO, font=("Consolas", 11, "bold"))

    def log_grafico(self, messaggio, tag=None):
        self.testo_log.config(state="normal")
        if tag:
            self.testo_log.insert("end", messaggio + "\n", tag)
        else:
            self.testo_log.insert("end", messaggio + "\n")
        self.testo_log.see("end")
        self.testo_log.config(state="disabled")


def main():
    radice = tk.Tk()
    FinestraJarvis(radice)
    radice.mainloop()


if __name__ == "__main__":
    main()
