# TODO

Solo attività aperte: quelle concluse sono nella cronologia di git.

## Rilascio per Windows

- [ ] Pubblicare la prima release con un tag `v*` e verificare `.github/workflows/release.yml`.
- [ ] Provare su Windows un aggiornamento dalle impostazioni, anche da amministratore.
- [ ] Provare l'installazione con `uv tool install git+https://github.com/Rigor64/PortWatch` e
  documentarla come alternativa.
- [ ] Pagina GitHub Pages con download e demo con dati di esempio, pubblicata in automatico.
- [ ] Completare `THIRD_PARTY_LICENSES` con i testi delle librerie incluse in Python (OpenSSL, zlib,
  SQLite e le altre): ora c'è solo il link. Controllare anche cosa include l'eseguibile Windows.
- [ ] Valutare in seguito un installer (per esempio Inno Setup).

## Linux

Verificati su Ubuntu 26.04 (eseguibile, installazione, porte confrontate con `ss`) e in un container
Ubuntu 22.04 (avvio con `sudo`, pausa, ripresa e riavvio). Restano da provare a mano sul desktop:

- [ ] Dal menu delle applicazioni PortWatch apre il browser senza terminale, anche se il browser era
  chiuso (Firefox e Chrome, anche Snap o Flatpak).
- [ ] Con il tasto destro sull'icona compare **Disinstalla**, che chiede conferma in una finestra.
- [ ] Con **Avvio → Amministratore**, dal menu compare la finestra della password; annullandola
  PortWatch si apre come utente standard.
- [ ] Un server avviato dal terminale di VS Code compare nel progetto giusto; pausa, ripresa,
  riavvio e chiusura funzionano.
- [ ] Le connessioni corrispondono a `ss -tunp`.
- [ ] Come amministratore il firewall in uso viene riconosciuto (ufw, firewalld, nftables, iptables).

## Avvio come amministratore su Windows

Scritto su Linux, coperto solo dai test automatici. Da provare:

- [ ] Con **Avvio → Amministratore** e `portwatch.exe` compare la richiesta UAC; in alto si legge
  "amministratore". Rifiutandola si apre come utente standard.
- [ ] Il browser, se era chiuso, non deve restare aperto con privilegi elevati.
- [ ] Riaprire la pagina di un PortWatch amministratore senza avviarne un secondo.
