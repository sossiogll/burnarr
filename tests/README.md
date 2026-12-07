# Test

I test girano nel container, con gli stessi strumenti dell'immagine di produzione e un masterizzatore simulato:

```bash
scripts/test.sh            # tutti i test
scripts/test.sh -k eject   # gli argomenti passano a pytest
```

Lo script costruisce lo stage `test` del `Dockerfile` (l'immagine di produzione più pytest e questa cartella) e lo
esegue. La CI fa lo stesso prima di pubblicare l'immagine: con un test rosso non si pubblica nulla.

## Il masterizzatore simulato

`fake-drive/` contiene script al posto di `dvd+rw-mediainfo`, `wodim`, `growisofs` ed `eject`. `conftest.py` li mette
in testa al `PATH`; `genisoimage` e `isoinfo` restano quelli veri (`fake-drive/genisoimage` chiama quello vero, dopo una
pausa se richiesta). Gli script rispondono secondo il file
`$FAKE_DRIVE_DIR/state`, che contiene una parola:

| Stato | Cosa simula |
|---|---|
| `empty` | nessun disco |
| `cd-mediainfo` | CD-R vuoto riconosciuto da `dvd+rw-mediainfo` (capacità nota) |
| `cd-wodim` | CD-R vuoto che `dvd+rw-mediainfo` non riconosce: burnarr passa a `wodim` (capacità ignota) |
| `dvd` | DVD+R vuoto |
| `data-dvd`, `data-cd-wodim`, `data-cd-mediainfo` | disco già scritto: il contenuto è il file `$FAKE_DRIVE_DIR/sr0` |

`growisofs` e `wodim` stampano il progresso come quelli veri, copiano l'immagine in `sr0` e passano allo stato `data-*`;
`eject` torna a `empty`. Il device del drive (`DRIVE_DEVICE`) è il file `sr0`, così la verifica di burnarr rilegge
davvero ciò che è stato "scritto". Ogni lettura dello stato si aggiunge al file `$FAKE_DRIVE_DIR/calls`.

| Variabile | Default | Uso |
|---|---|---|
| `FAKE_DRIVE_DIR` | `/fake` | cartella con `state` e `sr0` |
| `FAKE_DRIVE_DELAY` | `0.5` | secondi fra due righe di progresso; nei test `0`, o di più per occupare il drive |
| `FAKE_DRIVE_CORRUPT` | `0` | con `1`, `growisofs` scrive sbagliato il primo byte del disco |
| `FAKE_ISO_DELAY` | `0` | secondi di attesa prima di creare l'ISO, per annullare un job in quella fase |

Lo stesso simulatore serve a provare l'interfaccia a mano: si monta la cartella in un container di burnarr e si cambia
lo stato scrivendo nel file. Se il file viene dal Mac (OrbStack), arriva nel container con qualche secondo di ritardo.
