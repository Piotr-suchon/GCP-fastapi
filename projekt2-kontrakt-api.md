# Projekt 2 z 3: wypożyczalnia sprzętu

## Cel

Stworzyć i wdrożyć aplikację chmurową na GCP do rezerwacji sprzętu. Pracownik dodaje sprzęt do oferty. Klient sprawdza dostępność, rezerwuje sprzęt na podany termin i pobiera potwierdzenie PDF.

## Wymagania

- API dostępne przez HTTPS na zarządzanej platformie. Należy określić zasady skalowania aplikacji.
- Produkty mogą mieć różne pola, np. `{"name":"piła tarczowa","tarcza":"235mm","moc":"1700W", ...}` oraz `{"name":"młot","masa":"35kg", ...}`. Dane sprzętu i rezerwacji pozostają po ponownym wdrożeniu aplikacji.
- Należy uzasadnić wybór usług GCP wykorzystanych w aplikacji.
- Zdjęcia i PDF pozostają dostępne po restarcie i ponownym wdrożeniu API. Dostęp do potwierdzeń jest ograniczony czasowo.
- Zdjęcia nie mogą być przechowywane w bazie danych, również jako base64. W bazie należy zapisać jedynie adres zdjęcia, a sam plik przechowywać osobno w chmurze.
- Zdarzenie utworzenia rezerwacji automatycznie uruchamia osobną funkcję generującą PDF w tle.
- Potwierdzenie jest pobierane przez podpisany link ważny 5 minut.
- API automatycznie oblicza cenę na podstawie terminu rezerwacji i ceny sprzętu za dzień.
- Nie można podwójnie zarezerwować tego samego sprzętu w pokrywających się terminach, także przy równoległych żądaniach.

## Przypadki użycia

Klient rezerwuje piłę na 10-12 grudnia 2026 r. Trzy dni po 50 zł dają cenę 150 zł.

### 1. Pracownik dodaje piłę

Wywołuje `POST /equipment` ze stałym tokenem pracownika. W JSON przesyła nazwę, cenę za dzień i parametry piły. API zapisuje dane i zwraca ID `saw-1`. Następnie pracownik wywołuje `POST /equipment/saw-1/image` z tym samym tokenem, przesyłając plik zdjęcia w polu `image` przez `multipart/form-data`. API zapisuje zdjęcie w chmurze i przypisuje jego adres do sprzętu.

### 2. Klient rezerwuje piłę

Wywołuje `GET /equipment?from=2026-12-10&to=2026-12-12` i wybiera piłę `saw-1`. Następnie wywołuje `POST /reservations` z ID piły, datami i e-mailem. Otrzymuje ID `r-101`, token `T` i cenę 150 zł.

### 3. Funkcja generuje PDF

Zapisanie rezerwacji uruchamia osobną funkcję. Funkcja odczytuje rezerwację, tworzy potwierdzenie i zapisuje PDF w chmurze. Klient otrzymuje odpowiedź na rezerwację od razu, zanim dokument będzie gotowy.

### 4. Klient pobiera potwierdzenie

Wywołuje `GET /reservations/r-101` z nagłówkiem `Authorization: Bearer T`. Jeśli `pdf_url` to `null`, ponawia odczyt za chwilę. Gdy otrzyma link, otwiera PDF. Link działa przez 5 minut.

## Kontrakt API

Pięć endpointów. Body w JSON, z wyjątkiem wgrywania zdjęcia przez `multipart/form-data`. Ceny w złotych.

### GET /equipment

Lista sprzętu. Aby sprawdzić dostępność w terminie: `/equipment?from=2026-12-10&to=2026-12-12`.

**Request:** brak body.

**Response:**

```json
[
  {
    "id": "saw-1",
    "name": "piła tarczowa",
    "daily_price": 50,
    "image_url": "https://ADRES-ZDJECIA/pila.jpg",
    "tarcza": "235mm",
    "moc": "1700W"
  },
  {
    "id": "hammer-1",
    "name": "młot",
    "daily_price": 80,
    "image_url": "https://ADRES-ZDJECIA/mlot.jpg",
    "masa": "35kg"
  }
]
```

Przed wgraniem zdjęcia `image_url` ma wartość `null`.

### POST /equipment

Dodanie sprzętu. Nagłówek `Authorization: Bearer TOKEN_PRACOWNIKA`. To stały token ustawiony w konfiguracji API, bez logowania i kont pracowników.

**Pola obowiązkowe:**

- `name` - nazwa sprzętu (string).
- `daily_price` - cena za dzień w złotych (liczba większa od 0).

Pozostałe pola opisujące sprzęt, np. `tarcza`, `moc` lub `masa`, są opcjonalne.

**Request:**

```json
{
  "name": "piła tarczowa",
  "daily_price": 50,
  "tarcza": "235mm",
  "moc": "1700W"
}
```

**Parametry sprzętu mogą być różne.** Piła ma `tarcza` i `moc`, a młot może mieć `masa`. API zapisuje i zwraca te parametry na liście sprzętu. Wspólne pola żądania to `name` i `daily_price`.

**Response:**

```json
{"id": "saw-1"}
```

### POST /equipment/{id}/image

Wgranie zdjęcia do istniejącego sprzętu, np. `/equipment/saw-1/image`. Nagłówek `Authorization: Bearer TOKEN_PRACOWNIKA`.

**Request:** `multipart/form-data`, obowiązkowe pole `image` zawierające plik zdjęcia.

```text
image: plik pila.jpg
```

API zapisuje plik w chmurze i dopisuje jego adres do sprzętu. W bazie przechowuje tylko adres zdjęcia.

**Response:**

```json
{"image_url": "https://ADRES-ZDJECIA/pila.jpg"}
```

### POST /reservations

Rezerwacja sprzętu. API oblicza cenę, zapisuje rezerwację i zwraca losowy token dostępu do niej. Zapis uruchamia generowanie PDF w tle.

**Request:**

```json
{
  "equipment_id": "saw-1",
  "from": "2026-12-10",
  "to": "2026-12-12",
  "email": "anna@example.com"
}
```

**Response:**

```json
{
  "id": "r-101",
  "token": "LOSOWY_TOKEN_REZERWACJI",
  "total_price": 150
}
```

Cena obejmuje oba końce terminu: 10-12 grudnia to 3 dni. Zajętego terminu nie można zarezerwować ponownie. Klient nie może cofnąć rezerwacji.

### GET /reservations/{id}

Odczyt rezerwacji, np. `/reservations/r-101`. Nagłówek `Authorization: Bearer LOSOWY_TOKEN_REZERWACJI`.

**Request:** brak body.

**Response:**

```json
{
  "equipment_id": "saw-1",
  "from": "2026-12-10",
  "to": "2026-12-12",
  "total_price": 150,
  "pdf_url": "https://ADRES-PLIKU/potwierdzenie.pdf?PODPIS"
}
```

Dopóki PDF powstaje, `pdf_url` ma wartość `null`. Po wygenerowaniu PDF każde wywołanie zwraca podpisany link ważny 5 minut. Token klienta daje dostęp tylko do jego rezerwacji.

## Sposób oddania

W repozytorium `gcp` na wydziałowej Gitei utwórz folder `projekt2` o strukturze:

```text
projekt2/
├── src/       - kod aplikacji i funkcji
└── raport.md  - opis kroków wykonania i wdrożenia projektu
```
