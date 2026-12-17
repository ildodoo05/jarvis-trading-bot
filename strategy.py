# ============================================================
# strategy.py - La strategia di trading (incrocio di medie mobili)
#
# Come funziona, in parole semplici:
#   - Calcoliamo la media dei prezzi delle ultime 9 candele (SMA veloce)
#     e delle ultime 21 candele (SMA lenta). Con candele da 15 minuti
#     (config.yaml) sono segnali molto più frequenti che con le 1 ora.
#   - Se la media veloce INCROCIA dal basso verso l'alto la media lenta,
#     è un segnale di possibile salita -> compriamo ("BUY").
#   - Se la media veloce incrocia dall'alto verso il basso,
#     è un segnale di possibile discesa -> vendiamo ("SELL").
#
# Questo file contiene solo calcoli: non compra né vende nulla.
# ============================================================


def calcola_sma(chiusure, periodo):
    """Calcola la media mobile semplice (SMA) per una lista di prezzi.

    Restituisce una lista della stessa lunghezza: i primi (periodo-1)
    elementi sono None perché non ci sono ancora abbastanza dati.
    """
    sma = []
    for i in range(len(chiusure)):
        if i + 1 < periodo:
            sma.append(None)
        else:
            finestra = chiusure[i + 1 - periodo:i + 1]
            sma.append(sum(finestra) / periodo)
    return sma


def valuta_segnale(chiusure, periodo_veloce, periodo_lento):
    """Guarda le ultime due candele CHIUSE e dice se c'è un incrocio.

    Restituisce:
      "BUY"  -> la media veloce ha appena incrociato sopra la lenta
      "SELL" -> la media veloce ha appena incrociato sotto la lenta
      None   -> nessun incrocio nell'ultima candela

    Nota: usiamo solo candele chiuse. La candela attualmente in formazione
    (ultimo elemento) viene scartata da chi chiama questa funzione.
    """
    if len(chiusure) < periodo_lento + 1:
        return None  # dati insufficienti, aspettiamo

    sma_veloce = calcola_sma(chiusure, periodo_veloce)
    sma_lenta = calcola_sma(chiusure, periodo_lento)

    # Ultima candela chiusa e quella prima
    v_ora, l_ora = sma_veloce[-1], sma_lenta[-1]
    v_prima, l_prima = sma_veloce[-2], sma_lenta[-2]

    if None in (v_ora, l_ora, v_prima, l_prima):
        return None

    # Incrocio verso l'alto: prima era sotto (o pari), ora è sopra
    if v_prima <= l_prima and v_ora > l_ora:
        return "BUY"

    # Incrocio verso il basso: prima era sopra (o pari), ora è sotto
    if v_prima >= l_prima and v_ora < l_ora:
        return "SELL"

    return None
