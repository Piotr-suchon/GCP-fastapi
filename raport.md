# Projekt 2 z 3 – wypożyczalnia sprzętu w Google Cloud

- **Repozytorium kodu:** [GCP-fastapi](https://github.com/Piotr-suchon/GCP-fastapi)
- **Projekt GCP:** `project-36a43ea7-a4d4-4972-aaa`
- **Region:** `us-central1` (Iowa)
- **Adres API:** [gcp-fastapi](https://gcp-fastapi-219300707263.us-central1.run.app)
- **Dokumentacja i testowanie API:** [Swagger UI](https://gcp-fastapi-219300707263.us-central1.run.app/docs)

## 1. Architektura i wybór usług GCP

| Usługa | Zastosowanie i uzasadnienie wyboru |
| --- | --- |
| Cloud Run | Uruchamianie FastAPI w zarządzanym kontenerze. Zapewnia dostęp przez HTTPS, automatyczne skalowanie i brak konieczności utrzymywania własnego serwera. |
| Cloud Run Functions | Uruchamianie dwóch niezależnych funkcji reagujących na zdarzenia. Generowanie PDF jest oddzielone od obsługi żądania HTTP. |
| Firestore | Trwała baza NoSQL przechowująca sprzęt, rezerwacje i blokady terminów. Dokumenty mogą mieć różne pola, a transakcje umożliwiają atomowy zapis rezerwacji. |
| Cloud Storage | Przechowywanie zdjęć, plików z zadaniami JSON i potwierdzeń PDF niezależnie od cyklu życia instancji aplikacji. |
| Eventarc | Kierowanie zdarzeń utworzenia dokumentu Firestore i obiektu Cloud Storage do odpowiednich funkcji. |
| Pub/Sub | Mechanizm transportu zdarzeń wykorzystywany przez Eventarc, między innymi dla zdarzeń Cloud Storage. Aplikacja nie musi samodzielnie obsługiwać kolejki wiadomości. |
| IAM | Zarządzanie dostępem do zasobów za pomocą odrębnych kont usług i przypisanych im ról. |
| Secret Manager | Przechowywanie stałego tokena pracownika poza kodem źródłowym aplikacji. |
| IAM Service Account Credentials API | Podpisywanie adresów URL PDF przy użyciu tożsamości konta usługi, bez pliku klucza prywatnego. |
| Cloud Build | Automatyczne budowanie i wdrażanie kodu z repozytorium GitHub. |
| Artifact Registry | Przechowywanie obrazów kontenerów przygotowanych przez Cloud Build. |
| Cloud Logging | Diagnostyka błędów uruchamiania usług, uprawnień i wykonania funkcji. |

### 1.1. Diagram architektury

```mermaid
flowchart TD
    E[Pracownik] -->|HTTPS + token pracownika| API[Cloud Run: gcp-fastapi]
    C[Klient] -->|HTTPS: lista i rezerwacja| API
    API -->|Dokumenty i transakcje| DB[(Firestore: equipment-api)]
    API -->|Przesyłanie zdjęć| IM[(Cloud Storage: zdjęcia)]
    SM[Secret Manager] -->|EMPLOYEE_TOKEN| API
    DB -->|Utworzenie rezerwacji| EV1[Eventarc: reservation-created]
    EV1 --> D[Cloud Run Function: reservation-dispatcher]
    D -->|Zadanie JSON| JB[(Cloud Storage: zadania)]
    JB -->|Finalizacja obiektu| EV2[Eventarc: job-uploaded]
    EV2 --> R[Cloud Run Function: report-generator]
    DB -->|Dane rezerwacji| R
    R -->|Zapis PDF| PB[(Cloud Storage: raporty)]
    R -->|Aktualizacja pdf_path| DB
    API -->|Podpisywanie URL przez IAM| IAM[IAM Credentials API]
    API -->|Podpisany URL na 5 minut| C
    C -->|Pobranie PDF podpisanym URL| PB
```

Danych aplikacji i plików nie przechowuję na lokalnym dysku kontenera. Dzięki temu ponowne wdrożenie, restart lub zmniejszenie liczby instancji do zera nie powodują utraty danych zapisanych w Firestore i Cloud Storage.

## 2. Konfiguracja Google Cloud Platform

Do wdrożenia usług potrzebowałem aktywnych rozliczeń w projekcie GCP i włączonych interfejsów API, w szczególności Cloud Run, Cloud Build, Artifact Registry, Firestore, Cloud Storage, Eventarc, Pub/Sub, Secret Manager oraz IAM Service Account Credentials API. Część z nich konsola włącza automatycznie podczas tworzenia zasobów.

### 2.1. Utworzenie kont usług (IAM)

Utworzyłem trzy odrębne konta usług: `equipment-api`, `reservation-dispatcher` i `report-generator`. Podział ogranicza uprawnienia poszczególnych komponentów i umożliwia używanie tożsamości przypisanych do Cloud Run zamiast wspólnego konta z szerokim dostępem.

1. W menu **IAM i administracja → Konta usługi** wybrałem opcję utworzenia nowego konta usługi.

![Tworzenie konta usługi](images/service_acc1.png)

2. Utworzyłem konto `equipment-api`, które jest tożsamością głównego API.

![Nazwa i identyfikator konta equipment-api](images/service_acc2.png)

3. Podczas konfiguracji wybrałem rolę Cloud Storage Object User (`roles/storage.objectUser`), potrzebną do przesyłania obiektów. Szczegółowe uprawnienia do poszczególnych bucketów pokazałem w następnym podrozdziale.

![Wybór roli Cloud Storage Object User](images/service_acc3.png)

4. Utworzyłem konto `reservation-dispatcher`. Funkcja ma zapisywać pliki JSON z identyfikatorami rezerwacji, dlatego potrzebuje uprawnień do tworzenia obiektów w buckecie z zadaniami.

![Tworzenie konta reservation-dispatcher](images/service_acc6.png)

![Wybór roli do zapisu zadań](images/service_acc7.png)

5. Utworzyłem konto `report-generator`, używane podczas odczytu zadania i danych rezerwacji oraz generowania pliku PDF.

![Tworzenie konta report-generator](images/service_acc8.png)

![Wybór ról Firestore i Cloud Storage dla generatora](images/service_acc9.png)

6. Dla tożsamości używanych przez aktywatory Eventarc przewidziałem rolę Cloud Run Invoker (`roles/run.invoker`), umożliwiającą uwierzytelnione wywołanie odpowiedniej funkcji Cloud Run. W projekcie wykorzystałem istniejące konta obu funkcji również jako tożsamości ich aktywatorów.

![Wybór roli Cloud Run Invoker](images/service_acc10.png)

Podstawowe role wymagane przez komponenty uzupełniłem w kolejnych etapach. Uprawnienia do obiektów najlepiej ograniczyć do właściwych bucketów, a uprawnienie do podpisywania do konta podpisującego. Część zrzutów pokazuje początkowe nadawanie ról na poziomie projektu, dlatego samo wybranie roli w kreatorze nie zastępuje kontroli jej rzeczywistego zakresu w IAM.

### 2.2. Utworzenie bucketów Cloud Storage

Utworzyłem trzy buckety w regionie `us-central1`:

| Nazwa bucketa | Przeznaczenie | Dostęp |
| --- | --- | --- |
| `equipment_images_proj2` | Zdjęcia sprzętu | Zapis przez API. |
| `reservations_jobs_proj2` | Zadania generowania PDF (`jobs/<reservation_id>.json`) | Prywatny, używany przez obie funkcje. |
| `reservations_reports_proj2` | Potwierdzenia PDF (`reports/<reservation_id>.pdf`) | Prywatny; klient otrzymuje czasowy podpisany URL. |

Wybór wspólnego regionu ogranicza przesyłanie danych pomiędzy regionami i upraszcza konfigurację aktywatorów zdarzeń.

#### 2.2.1. Konfiguracja bucketa

1. W Cloud Storage wybrałem opcję utworzenia bucketa i wpisałem unikalną nazwę. Przykład przedstawia bucket zdjęć.

![Nazwa bucketa equipment_images_proj2](images/bucket1.png)

2. Wybrałem lokalizację regionalną `us-central1`.

![Wybór regionu bucketa](images/bucket2.png)

3. Ustawiłem klasę pamięci **Standard**, odpowiednią dla plików odczytywanych na bieżąco przez API i klientów.

![Wybór klasy pamięci Standard](images/bucket3.png)

4. Pozostawiłem domyślną ochronę soft delete, umożliwiającą odzyskanie usuniętych obiektów w skonfigurowanym okresie (na zrzucie domyślnie 7 dni), oraz szyfrowanie kluczem zarządzanym przez Google. Mechanizm ten nie służy do ograniczania ważności linków PDF — czas dostępu jest kontrolowany przez podpisany URL.

![Ustawienia ochrony i szyfrowania obiektów](images/bucket4.png)

5. Początkowo włączyłem blokadę dostępu publicznego i jednolitą kontrolę dostępu na poziomie bucketa (Uniform bucket-level access). Buckety z zadaniami i PDF pozostają niepubliczne.

![Początkowe ustawienia kontroli dostępu](images/bucket5.png)

#### 2.2.2. Nadanie uprawnień do bucketów

W zakładce **Uprawnienia** wybrałem opcję przyznania dostępu odpowiednim podmiotom.

![Przyznawanie dostępu do bucketa](images/bucket6.png)

W buckecie zdjęć nadałem kontu `equipment-api` rolę Cloud Storage Object User. Pozwala ona aplikacji zapisywać obiekty przesyłane przez pracownika.

![Uprawnienia konta API do bucketa zdjęć](images/bucket7.png)

Wyłączyłem blokadę dostępu publicznego **wyłącznie dla bucketa zdjęć**.

![Usunięcie blokady dostępu publicznego dla zdjęć](images/bucket8.png)

W buckecie `reservations_jobs_proj2` nadałem kontu `reservation-dispatcher` rolę Cloud Storage Object User, aby mogło zapisywać zadania JSON.

![Uprawnienia dispatchera do bucketa z zadaniami](images/bucket10.png)

Kontu `report-generator` nadałem na tym samym buckecie rolę Cloud Storage Object Viewer, umożliwiającą odczytywanie plików z zadaniami.

![Uprawnienia generatora do odczytu zadań](images/bucket11.png)

W buckecie `reservations_reports_proj2` nadałem kontu `report-generator` rolę Cloud Storage Object User, aby mogło zapisywać wygenerowane potwierdzenia.

![Uprawnienia generatora do zapisu PDF](images/bucket12.png)

Kontu `equipment-api` nadałem rolę Cloud Storage Object Viewer w buckecie z raportami, niezbędną do odczytu PDF przy użyciu adresu podpisanego przez to konto.

![Uprawnienia API do bucketa raportów](images/bucket13.png)

W bucketach z zadaniami i raportami zachowałem blokadę dostępu publicznego i nie nadałem ról podmiotom `allUsers` ani `allAuthenticatedUsers`. Podpisany URL umożliwia dostęp do konkretnego obiektu w ramach podpisanej operacji bez zmiany bucketa na publiczny.

### 2.3. Konfiguracja bazy Firestore

W Google Cloud Console wybrałem Firestore i utworzyłem bazę o identyfikatorze `equipment-api` w wersji Standard. Wybrałem restrykcyjne reguły bezpieczeństwa dla dostępu klienckiego. Pythonowe biblioteki serwerowe korzystają z uprawnień IAM kont usług.

![Tworzenie bazy equipment-api w wersji Standard](images/firestore1.png)

Bazę umieściłem w regionie `us-central1`, tym samym co usługi Cloud Run i buckety.

![Wybór lokalizacji bazy Firestore](images/firestore2.png)

Użyłem właściwego identyfikatora bazy, ponieważ nie jest to baza `(default)`. Zarówno w API (`api/main.py`), jak i w generatorze raportów (`functions/report_generator/main.py`) ustawiłem `database="equipment-api"`.

Zaprojektowałem trzy kolekcje, które aplikacja tworzy przy pierwszym zapisie dokumentów:

| Kolekcja | Przechowywane dane |
| --- | --- |
| `equipment` | Nazwa, cena dzienna, `image_url` i dowolne parametry sprzętu, np. moc lub masa. |
| `reservations` | ID sprzętu, nazwa sprzętu, adres e-mail, daty, ceny, skrót tokena (`token_hash`) i ścieżka do PDF (`pdf_path`). |
| `equipment_locks` | Blokady terminów: `equipment_id`, `reservation_id`, `day`. Identyfikator dokumentu łączy ID sprzętu i datę. |

Do zapisu i odczytu dokumentów API oraz generator raportów potrzebują roli Cloud Datastore User (`roles/datastore.user`). Nazwa roli zawiera Datastore, mimo że wykorzystywana jest baza Firestore.

### 2.4. Uprawnienia do obsługi zdarzeń Eventarc

Dla zdarzeń Cloud Storage konieczne jest umożliwienie zarządzanemu kontu usługi Cloud Storage publikowania powiadomień w Pub/Sub. W ustawieniach Cloud Storage odczytałem identyfikator tego konta.

![Odnalezienie konta usługi Cloud Storage](images/events1.png)

Następnie w **IAM i administracja → Uprawnienia** wybrałem przyznanie dostępu na poziomie projektu.

![Przyznawanie uprawnień IAM na poziomie projektu](images/events2.png)

Zarządzanemu kontu `service-219300707263@gs-project-accounts.iam.gserviceaccount.com` przypisałem rolę Pub/Sub Publisher (`roles/pubsub.publisher`). Konto to należy do Google Cloud Storage, a nie do kodu API lub generatora.

![Rola Pub/Sub Publisher dla agenta Cloud Storage](images/events3.png)

Tożsamości aktywatorów `reservation-dispatcher` i `report-generator` wymagają roli Eventarc Event Receiver (`roles/eventarc.eventReceiver`) oraz Cloud Run Invoker na odpowiednich usługach docelowych. Jeżeli konsola zgłasza dodatkową konieczność nadania roli Service Account Token Creator zarządzanemu agentowi Pub/Sub, przyznaje się ją wskazanemu przez konsolę agentowi, aby mógł tworzyć tokeny potrzebne do uwierzytelnionego dostarczania zdarzeń.

### 2.5. Wdrożenie funkcji report-generator

Funkcja `report-generator` otrzymuje zdarzenie o utworzeniu pliku z zadaniem JSON, odczytuje dane rezerwacji z Firestore, tworzy dokument PDF za pomocą ReportLab, zapisuje go w buckecie z raportami i aktualizuje `pdf_path` w dokumencie rezerwacji.

#### 2.5.1. Tworzenie funkcji i ustawienia wykonawcze

1. W Cloud Run wybrałem opcję **Napisz funkcję**.

![Tworzenie funkcji w Cloud Run](images/raport1.png)

2. Ustawiłem nazwę `report-generator`, region `us-central1` i środowisko wykonawcze Python 3.15, zgodnie z konfiguracją widoczną na zrzucie.

![Ustawienia wdrażania report-generator](images/raport2.png)

3. Wybrałem wymaganie uwierzytelniania IAM oraz konto usługi `report-generator`. Funkcja nie musi być publiczna, ponieważ wywołuje ją Eventarc.

![Uwierzytelnianie i tożsamość generatora](images/raport3.png)

4. Skonfigurowałem autoskalowanie od 0 do 3 instancji, rozliczanie na podstawie żądań, limit czasu żądania 300 s i współbieżność 80 żądań na instancję.

![Ustawienia skalowania report-generator](images/raport4.png)

5. W zakładce **Kontenery** dodałem zmienne środowiskowe, aby nazwy bucketów nie musiały być zapisane na stałe w kodzie generatora.

![Konfiguracja kontenera i zmiennych środowiskowych](images/raport5.png)

| Zmienna | Wartość |
| --- | --- |
| `GCS_JOBS_BUCKET` | `reservations_jobs_proj2` |
| `GCS_REPORTS_BUCKET` | `reservations_reports_proj2` |

![Zmienne środowiskowe funkcji generującej PDF](images/raport6.png)

#### 2.5.2. Połączenie z repozytorium i Cloud Build

1. W zakładce **Źródło** wybrałem połączenie repozytorium GitHub z Cloud Build.

![Konfiguracja źródła kodu funkcji](images/raport7.png)

2. W konfiguracji integracji GitHub wybrałem konkretne repozytorium `Piotr-suchon/GCP-fastapi`, z którego Cloud Build pobiera kod.

![Wybór repozytorium w integracji GitHub](images/raport8.png)

3. Wskazałem repozytorium źródłowe w konsoli GCP i zatwierdziłem konfigurację połączenia.

![Wybór repozytorium źródłowego report-generator](images/raport9.png)

4. Skonfigurowałem automatyczne budowanie kodu z gałęzi `main` za pomocą Google Cloud Buildpacks.

| Pole | Wartość |
| --- | --- |
| Gałąź | `^main$` |
| Typ kompilacji | Google Cloud Buildpacks |
| Katalog kontekstu kompilacji | `/functions/report_generator` |
| Punkt wejścia (polecenie startowe) | Puste – domyślne polecenie środowiska funkcji |
| Element docelowy funkcji | `generate_report` |

![Konfiguracja kompilacji i elementu docelowego generatora](images/raport10.png)

Każda zmiana kodu objęta aktywatorem Cloud Build może spowodować zbudowanie obrazu, zapisanie go w Artifact Registry i wdrożenie nowej rewizji funkcji.

#### 2.5.3. Aktywator Eventarc job-uploaded

W zakładce **Aktywatory** funkcji `report-generator` dodałem aktywator Cloud Storage obsługiwany przez Eventarc.

![Dodanie aktywatora Cloud Storage do report-generator](images/raport11.png)

| Parametr | Wartość |
| --- | --- |
| Nazwa aktywatora | `job-uploaded` |
| Dostawca zdarzeń | Cloud Storage |
| Typ zdarzenia | `google.cloud.storage.object.v1.finalized` |
| Typ danych zdarzenia | `application/json` |
| Bucket źródłowy | `reservations_jobs_proj2` |
| Region | `us-central1` |
| Konto usługi aktywatora | `report-generator` |
| Usługa docelowa | `report-generator` |
| Ścieżka URL | `/` |

![Konfiguracja zdarzenia finalizacji obiektu i wskazanie bucketa](images/raport12.png)

Na etapie tworzenia aktywatora uzupełniłem wskazane przez konsolę role agenta Pub/Sub oraz Eventarc Event Receiver, sprawdziłem zgodność regionu bucketa i aktywatora (`us-central1`) i zapisałem ustawienia.

![Ścieżka URL i opcja ponawiania prób aktywatora](images/raport13.png)

Ustawiłem ścieżkę URL `/`. W razie włączenia ponawiania prób kod chroni przed nadpisaniem już wygenerowanego dokumentu (`if_generation_match=0`) i umożliwia bezpieczne ponowienie aktualizacji Firestore.

### 2.6. Wdrożenie funkcji reservation-dispatcher

Funkcja `reservation-dispatcher` reaguje na utworzenie dokumentu w kolekcji `reservations`. Pobiera identyfikator rezerwacji z atrybutu zdarzenia i zapisuje niewielkie zadanie w formacie JSON do bucketa `reservations_jobs_proj2`. Dzięki temu zapis rezerwacji automatycznie rozpoczyna dalsze przetwarzanie.

1. Utworzyłem funkcję `reservation-dispatcher` w regionie `us-central1` ze środowiskiem Python 3.15.

![Ustawienia wdrażania reservation-dispatcher](images/dispatcher1.png)

2. Dodałem zmienną środowiskową `GCS_JOBS_BUCKET` o wartości `reservations_jobs_proj2`.

![Zmienna środowiskowa dispatchera](images/dispatcher2.png)

3. Ustawiłem wymaganie uwierzytelniania IAM i wskazałem konto usługi `reservation-dispatcher`.

![Uwierzytelnianie i tożsamość dispatchera](images/dispatcher3.png)

4. Ustawiłem autoskalowanie od 0 do 3 instancji, rozliczanie na podstawie żądań i limit czasu żądania 300 s.

![Ustawienia skalowania reservation-dispatcher](images/dispatcher4.png)

5. Połączyłem usługę z tym samym repozytorium GitHub za pomocą Cloud Build.

![Repozytorium źródłowe dispatchera](images/dispatcher5.png)

6. Skonfigurowałem budowanie z właściwego podkatalogu i wskazałem funkcję docelową.

| Pole | Wartość |
| --- | --- |
| Gałąź | `^main$` |
| Typ kompilacji | Google Cloud Buildpacks |
| Katalog kontekstu kompilacji | `/functions/reservation_dispatcher` |
| Punkt wejścia (polecenie startowe) | Puste |
| Element docelowy funkcji | `enqueue_reservation` |

![Konfiguracja kompilacji reservation-dispatcher](images/dispatcher6.png)

#### 2.6.1. Aktywator Eventarc reservation-created

W zakładce **Aktywatory** dodałem aktywator Firestore.

![Dodanie aktywatora Eventarc do dispatchera](images/dispatcher7.png)

| Parametr | Wartość |
| --- | --- |
| Nazwa aktywatora | `reservation-created` |
| Dostawca zdarzeń | Cloud Firestore |
| Typ zdarzenia | `google.cloud.firestore.document.v1.created` |
| Typ danych zdarzenia | `application/protobuf` |
| Region | `us-central1` |
| Filtr `database` | `equipment-api` |
| Filtr `document` (wzór ścieżki) | `reservations/{reservationId}` |
| Konto usługi | `reservation-dispatcher` |
| Usługa docelowa | `reservation-dispatcher` |
| Ścieżka URL | `/` |

![Konfiguracja zdarzenia utworzenia dokumentu Firestore](images/dispatcher8.png)

Dodałem filtr ścieżki dokumentu, aby zdarzenia z innych kolekcji nie uruchamiały funkcji. Typ `created` powoduje, że późniejsza aktualizacja pola `pdf_path` nie tworzy kolejnego zadania generowania PDF.

![Filtry bazy i ścieżki dokumentu rezerwacji](images/dispatcher9.png)

Przykładowy plik zadania `jobs/r-101.json` zawiera jedynie identyfikator rezerwacji:

```json
{
  "reservation_id": "r-101"
}
```

Funkcja nie zapisuje w zadaniu tokena klienta ani pliku PDF. Zapis pliku JSON aktywuje funkcję `report-generator`. Warunek `if_generation_match=0` zapobiega wielokrotnemu utworzeniu tego samego obiektu w przypadku ponownego dostarczenia zdarzenia.

### 2.7. Token pracownika i podpisywanie adresów PDF

#### 2.7.1. Secret Manager

Aby nie przechowywać tokena pracownika bezpośrednio w kodzie, w Secret Manager wybrałem opcję utworzenia nowego obiektu tajnego.

![Tworzenie obiektu tajnego w Secret Manager](images/emplayee-token1.png)

Utworzyłem sekret `equipment-employee-token`. Zawiera on losowy token, którego pracownik używa w nagłówku `Authorization: Bearer <TOKEN_PRACOWNIKA>`.

[Zrzut formularza tworzenia sekretu (emplayee-token2.png)](images/emplayee-token2.png)

> **Uwaga dotycząca bezpieczeństwa:** ten zrzut pokazuje wartość używanego na etapie konfiguracji sekretu, dlatego odwołanie pozostawiłem jako link, a nie obraz osadzony w raporcie. Przed oddaniem lub publikacją muszę zamaskować wartość tokena na zrzucie, zmienić ujawniony token w Secret Manager i wdrożyć nową rewizję API. Po zanonimizowaniu obrazu mogę zastąpić link składnią obrazu Markdown z tą samą ścieżką. Wartości sekretów nie powinienem zapisywać w raporcie, kodzie ani historii repozytorium.

Kontu `equipment-api` nadałem rolę Secret Manager Secret Accessor (`roles/secretmanager.secretAccessor`), aby Cloud Run mógł udostępnić sekret jako zmienną środowiskową usługi.

![Nadanie roli Secret Manager Secret Accessor](images/emplayee-token3.png)

#### 2.7.2. Podpisywanie adresów URL bez kluczy prywatnych

Konto `equipment-api` potrzebuje uprawnienia do podpisywania adresów URL przy użyciu IAM Credentials API. W tym celu przypisałem rolę Service Account Token Creator (`roles/iam.serviceAccountTokenCreator`) dla tożsamości podpisującej; zgodnie z zasadą minimalnych uprawnień rola powinna być ograniczona do konta podpisującego.

![Konfiguracja roli Service Account Token Creator](images/tokens1.png)

W kodzie pobieram poświadczenia przez `google.auth.default()`, uzyskuję token dostępu i wywołuję `generate_signed_url` z parametrami `version="v4"`, `method="GET"` oraz `expiration=timedelta(minutes=5)`. Adres URL generuję dopiero po zweryfikowaniu tokena konkretnej rezerwacji, korzystając z tożsamości konta usługi (ADC).

### 2.8. Wdrożenie API FastAPI na Cloud Run

Po utworzeniu zasobów oraz funkcji zdarzeniowych wdrożyłem główną aplikację HTTP.

1. W Cloud Run wybrałem połączenie z repozytorium źródłowym.

![Połączenie repozytorium dla usługi API](images/api1.png)

2. Użyłem Cloud Build do automatycznego budowania i wdrażania kodu z repozytorium GitHub.

![Konfiguracja ciągłego wdrażania API z GitHub](images/api2.png)

3. Ustawiłem nazwę usługi `gcp-fastapi` i region `us-central1`.

![Ustawienia wdrażania gcp-fastapi](images/api3.png)

4. Włączyłem publiczny dostęp do usługi Cloud Run, aby klienci mogli korzystać z HTTP API bez konta GCP. Uprawnienie pracownika do dodawania sprzętu i zdjęć oraz uprawnienie klienta do odczytu rezerwacji weryfikuje sam FastAPI za pomocą odpowiednich tokenów Bearer. Jako tożsamość wykonawczą wskazałem konto `equipment-api`.

![Publiczne API i konto usługi equipment-api](images/api4.png)

5. Ustawiłem autoskalowanie w zakresie od 0 do 5 instancji, rozliczanie na podstawie żądań, 300 s limitu czasu żądania i współbieżność 80 żądań na instancję. Wcześniejsza konfiguracja wdrożenia API wskazuje także 1 vCPU i 512 MiB pamięci.

![Ustawienia autoskalowania API](images/api6.png)

6. Skonfigurowałem zmienne środowiskowe wykorzystywane w pliku `api/app/config.py`.

| Zmienna | Wartość |
| --- | --- |
| `GCP_PROJECT_ID` | `project-36a43ea7-a4d4-4972-aaa` |
| `GCS_IMAGES_BUCKET` | `equipment_images_proj2` |
| `GCS_REPORTS_BUCKET` | `reservations_reports_proj2` |
| `SIGNING_SERVICE_ACCOUNT` | `equipment-api@project-36a43ea7-a4d4-4972-aaa.iam.gserviceaccount.com` |

![Zmienne środowiskowe głównego API](images/api7.png)

7. Sekret `equipment-employee-token` powiązałem ze zmienną środowiskową `EMPLOYEE_TOKEN`; w konfiguracji widocznej na zrzucie wskazałem wersję `latest`.

![Powiązanie sekretu z EMPLOYEE_TOKEN](images/api8.png)

8. Kontu `equipment-api` nadałem rolę Cloud Datastore User (`roles/datastore.user`), umożliwiającą pracę na Firestore. Brak tego uprawnienia był przyczyną błędu `403 PermissionDenied` podczas pierwszych prób odczytu sprzętu, który API zwracało klientowi jako HTTP 500. Uzupełnienie roli rozwiązało problem.

![Nadanie roli Cloud Datastore User dla API](images/api9.png)

9. Dla API zastosowałem Google Cloud Buildpacks, gałąź `main` (`^main$`) i kontekst kompilacji `/api`. Nie ustawiałem elementu docelowego funkcji, ponieważ FastAPI jest zwykłą usługą webową, a nie Cloud Run Function. Plik `api/requirements.txt` zawiera zależności instalowane przy budowie obrazu.

Plik `api/Procfile` określa polecenie startowe:

```procfile
web: python main.py
```

W `api/main.py` serwer Uvicorn nasłuchuje na wszystkich interfejsach i porcie przekazanym przez Cloud Run:

```python
uvicorn.run(
    app,
    host="0.0.0.0",
    port=int(os.getenv("PORT", "8080"))
)
```

W trakcie przygotowania obrazu poprawiłem brakującą zależność `uvicorn` oraz ścieżki importów. Ponieważ kontekstem kompilacji jest `/api`, w kontenerze katalog `app` znajduje się bezpośrednio obok `main.py`, dlatego importy mają postać `from app...`, a nie `from api.app...`.

Po poprawnym wdrożeniu Cloud Run udostępnia automatycznie adres HTTPS. Nie jest konieczny osobny certyfikat SSL dla Uvicorn, ponieważ zakończeniem połączenia HTTPS zajmuje się platforma Cloud Run.

## 3. Role IAM i zasady skalowania

### 3.1. Role kont usług

Poniższa tabela przedstawia uprawnienia potrzebne do działania poszczególnych komponentów. Rolę do danych obiektowych należy w miarę możliwości nadawać na konkretnym buckecie, a rolę do odczytu sekretu na konkretnym sekrecie.

| Podmiot | Rola | Zasób lub cel |
| --- | --- | --- |
| `equipment-api` | `roles/datastore.user` | Odczyt i zapis dokumentów Firestore. |
| `equipment-api` | `roles/storage.objectUser` | Bucket zdjęć – przesyłanie obiektów. |
| `equipment-api` | `roles/storage.objectViewer` | Bucket raportów – dostęp do PDF. |
| `equipment-api` | `roles/secretmanager.secretAccessor` | Sekret tokena pracownika. |
| `equipment-api` | `roles/iam.serviceAccountTokenCreator` | Podpisywanie adresów przez konto podpisujące. |
| `reservation-dispatcher` | `roles/storage.objectUser` | Bucket z zadaniami. |
| `reservation-dispatcher` | `roles/eventarc.eventReceiver` | Odbieranie zdarzeń Eventarc. |
| `reservation-dispatcher` | `roles/run.invoker` | Wywołanie usługi reservation-dispatcher przez aktywator. |
| `report-generator` | `roles/datastore.user` | Odczyt rezerwacji i aktualizacja ścieżki PDF. |
| `report-generator` | `roles/storage.objectViewer` | Odczyt bucketa z zadaniami. |
| `report-generator` | `roles/storage.objectUser` | Zapis do bucketa raportów. |
| `report-generator` | `roles/eventarc.eventReceiver` | Odbieranie zdarzeń Eventarc. |
| `report-generator` | `roles/run.invoker` | Wywołanie usługi report-generator przez aktywator. |
| Agent Cloud Storage | `roles/pubsub.publisher` | Publikowanie powiadomień o obiektach. |
| Agent Pub/Sub | `roles/iam.serviceAccountTokenCreator` | Uwierzytelnione dostarczanie zdarzeń, gdy wymagane przez konfigurację projektu. |

### 3.2. Zasady skalowania aplikacji

| Usługa Cloud Run | Minimalna liczba instancji | Ustawiona maksymalna liczba instancji | Tryb skalowania | Rozliczanie |
| --- | ---: | ---: | --- | --- |
| `gcp-fastapi` | 0 | 5 | Automatyczne | Na podstawie żądań |
| `reservation-dispatcher` | 0 | 3 | Automatyczne | Na podstawie żądań |
| `report-generator` | 0 | 3 | Automatyczne | Na podstawie żądań |

Wartości wynikają z przedstawionych zrzutów konfiguracji. Limit czasu żądania ustawiłem na 300 s. API i generator PDF mają na pokazanych ekranach limit współbieżności 80 żądań na instancję; zrzut dispatchera nie przedstawia tej wartości.

Minimalna liczba instancji równa 0 umożliwia ograniczenie kosztów podczas bezczynności. W miarę wzrostu liczby żądań lub zdarzeń Cloud Run uruchamia kolejne instancje. Górne ustawienia skalowania mają ograniczać zużycie zasobów i obciążenie bazy. Proces generowania PDF skaluje się niezależnie od głównego API. Przy braku aktywnych instancji pierwsze żądanie może być obsługiwane z większym opóźnieniem (cold start).

Nie oparłem mechanizmu rezerwacji na współdzielonej pamięci procesu, lecz na transakcjach Firestore. Dzięki temu równoległa praca wielu instancji Cloud Run nie powoduje podwójnego zapisu tych samych terminów.

## 4. Struktura projektu Python

Kod rozdzieliłem na główną aplikację FastAPI oraz dwie niezależne funkcje. Każdą część wdrażam z własnego katalogu i z osobnym plikiem zależności.

```text
GCP-fastapi/
├── api/
│   ├── main.py
│   ├── Procfile
│   ├── requirements.txt
│   └── app/
│       ├── config.py
│       ├── controllers/
│       │   ├── equipment_controller.py
│       │   └── reservation_controller.py
│       ├── models/
│       │   ├── equipment.py
│       │   └── reservation.py
│       ├── repositories/
│       │   ├── equipment_repository.py
│       │   └── reservation_repository.py
│       ├── security/
│       │   └── auth.py
│       └── services/
│           ├── equipment_service.py
│           ├── reservation_service.py
│           └── storage_service.py
├── functions/
│   ├── reservation_dispatcher/
│   │   ├── main.py
│   │   └── requirements.txt
│   └── report_generator/
│       ├── main.py
│       ├── requirements.txt
│       └── fonts/
│           └── DejaVuSans.ttf
├── images/
├── .gitignore
├── README.md
├── projekt2-kontrakt-api.md
└── raport.md
```

### 4.1. Warstwy głównej aplikacji

| Element | Odpowiedzialność |
| --- | --- |
| `main.py` | Tworzenie aplikacji FastAPI, klientów Firestore i Cloud Storage, repozytoriów oraz serwisów; rejestrowanie routerów i uruchomienie Uvicorn. |
| `app/config.py` | Pobieranie konfiguracji ze zmiennych środowiskowych. `python-dotenv` umożliwia również konfigurację lokalną. |
| `controllers/` | Definiowanie endpointów HTTP, odczyt parametrów, przyjmowanie plików multipart i delegowanie pracy do warstwy usług. |
| `models/` | Walidacja danych wejściowych za pomocą Pydantic, np. dodatniej ceny sprzętu, dat i adresu e-mail. |
| `services/` | Logika biznesowa: dostępność sprzętu, obliczanie ceny, generowanie tokenów, autoryzacja rezerwacji, przetwarzanie zdjęć i podpisywanie URL. |
| `repositories/` | Warstwa dostępu do Firestore: tworzenie, odczyt oraz aktualizacja dokumentów i transakcyjny zapis rezerwacji. |
| `security/auth.py` | Weryfikacja tokena pracownika i pobieranie tokena rezerwacji z nagłówka HTTP Bearer. |
| `requirements.txt` | Lista bibliotek API, w tym FastAPI, Uvicorn, Pydantic, biblioteki Google Cloud i Pillow. |
| `Procfile` | Określenie polecenia startowego dla kontenera budowanego przez Buildpacks. |

Rozdzieliłem odpowiedzialności poszczególnych warstw, aby móc niezależnie zmieniać warstwę HTTP, logikę biznesową i sposób przechowywania danych.

```mermaid
flowchart LR
    HTTP[Żądanie HTTP] --> CTRL[Controller / APIRouter]
    CTRL --> VALID[Model Pydantic]
    CTRL --> AUTH[Weryfikacja Bearer]
    CTRL --> S[Service]
    S --> REP[Repository]
    REP --> DB[(Firestore)]
    S --> ST[StorageService]
    ST --> GCS[(Cloud Storage)]
    ST --> I[IAM Credentials API]
```

### 4.2. Funkcje zdarzeniowe

- `functions/reservation_dispatcher/main.py` – funkcja `enqueue_reservation`, dekorowana przez `@functions_framework.cloud_event`. Weryfikuje typ zdarzenia i ścieżkę dokumentu oraz tworzy plik `jobs/<id>.json`.
- `functions/report_generator/main.py` – funkcja `generate_report`, również obsługująca CloudEvents. Weryfikuje bucket i nazwę pliku zadania, odczytuje rezerwację, generuje PDF za pomocą ReportLab, a następnie aktualizuje pole `pdf_path` w Firestore. Do dokumentu dołączam czcionkę DejaVu Sans, umożliwiająca poprawne wyświetlanie polskich znaków.

## 5. Działanie aplikacji i realizacja wymagań

### 5.1. Kontrakt API

| Metoda i ścieżka | Autoryzacja | Działanie |
| --- | --- | --- |
| `GET /equipment` | Brak | Lista sprzętu; opcjonalne `from` i `to` filtrują dostępność. |
| `POST /equipment` | Token pracownika | Dodanie sprzętu, zwrócenie `id`. |
| `POST /equipment/{id}/image` | Token pracownika | Wgranie pliku `image` w `multipart/form-data`, zwrócenie `image_url`. |
| `POST /reservations` | Brak | Rezerwacja sprzętu, zwrócenie `id`, tokena oraz `total_price`. |
| `GET /reservations/{id}` | Token rezerwacji | Odczyt dat, ceny i pola `pdf_url`, które początkowo ma wartość `null`. |

Przykładowe żądanie dodania sprzętu:

```json
{
  "name": "Piła tarczowa",
  "daily_price": 50,
  "tarcza": "235 mm",
  "moc": "1700 W"
}
```

W modelu `EquipmentCreate` wykorzystałem `ConfigDict(extra="allow")`. Dzięki temu poszczególne urządzenia mogą mieć różne pola bez zmiany schematu kolekcji Firestore. Cena musi być dodatnia. Podczas dodawania sprzętu ustawiam `image_url` na `null`. Po przesłaniu zdjęcia usługa `StorageService` sprawdza jego rozmiar i format, przetwarza je do JPEG przy użyciu Pillow i zapisuje w Cloud Storage. Repozytorium aktualizuje jedynie adres zdjęcia, bez przechowywania obrazu jako base64 lub danych binarnych w bazie.

### 5.2. Cena i zabezpieczenie przed podwójną rezerwacją

Liczbę dni wyliczam z obu granicznych dat:

```python
number_of_days = (reservation.end_date - reservation.start_date).days + 1
```

Cenę całkowitą obliczam jako iloczyn liczby dni oraz ceny dziennej pobranej z Firestore. Do mnożenia wykorzystuję `Decimal`. Przykładowo rezerwacja od 10 do 12 grudnia obejmuje 3 dni, zatem przy cenie 50 zł/dzień koszt wynosi 150 zł. Aplikacja waliduje zakres dat od 1 do 366 dni; jest to dodatkowe ograniczenie implementacyjne projektu.

Samo sprawdzenie dostępności sprzętu przed wysłaniem rezerwacji nie gwarantuje ochrony przed równoległymi żądaniami. Dlatego w `ReservationRepository` wykorzystałem transakcję Firestore, w której aplikacja:

1. Sprawdza istnienie sprzętu.
2. Sprawdza dokumenty blokad dla wszystkich żądanych dni.
3. W przypadku zajętego dnia zwraca HTTP 409 Conflict.
4. W przeciwnym przypadku tworzy dokument blokady dla każdego dnia i dokument rezerwacji w tej samej transakcji.

Identyfikator blokady ma postać `<equipment_id>_<data>`. Dwie rezerwacje tego samego sprzętu w pokrywających się terminach próbują utworzyć co najmniej jeden dokument o tym samym ID. Warunki zapisu oraz izolacja transakcji Firestore uniemożliwiają zatwierdzenie obu takich rezerwacji. Przy wyczerpaniu prób transakcji aplikacja może zwrócić HTTP 503 z prośbą o ponowienie żądania.

## 6. Weryfikacja i testy końcowe

Po wdrożeniu sprawdziłem działanie API przez interaktywną dokumentację Swagger UI. Test uruchomienia obejmował także rozwiązanie problemów z brakującym Uvicorn, ścieżkami importów oraz uprawnieniami Firestore. Po poprawkach odczyt sprzętu działał prawidłowo. W trakcie konfiguracji sprawdziłem również przepływ zdarzeń funkcji poprzez utworzenie rezerwacji i automatyczne przygotowanie dokumentu PDF.

Poniższa tabela określa scenariusze odbiorcze oraz oczekiwane wyniki. Zrzuty dołączone do repozytorium dokumentują przede wszystkim konfigurację GCP; nie stanowią zapisu wszystkich wyników testów, dlatego test równoległości, odtworzenie po wdrożeniu i upływ ważności URL mogę udokumentować osobno, jeśli wymagany jest dowód ich wykonania.

| Scenariusz | Oczekiwany wynik |
| --- | --- |
| Dodanie dwóch rodzajów sprzętu z różnymi właściwościami | HTTP 201, różne ID, zachowanie dodatkowych pól w Firestore. |
| Dodanie sprzętu z błędnym tokenem | HTTP 401. |
| Wgranie prawidłowego zdjęcia | HTTP 200, obiekt w Cloud Storage oraz jego `image_url` w Firestore. |
| Sprawdzenie dostępności dla zajętego terminu | Zarezerwowany sprzęt nie znajduje się na liście dostępnych. |
| Rezerwacja na 3 dni przy cenie 50 zł | HTTP 201, `total_price` równe 150. |
| Dwie równoległe próby rezerwacji nakładających się terminów | Tylko jedna rezerwacja zatwierdzona; druga odrzucona (409 lub konflikt wymagający ponowienia – 503). |
| Automatyczne wygenerowanie potwierdzenia | Plik zadania JSON, plik PDF i aktualizacja `pdf_path` bez ręcznego wywołania funkcji. |
| Odczyt rezerwacji z innym tokenem | HTTP 401; brak dostępu do dokumentu. |
| Pobranie PDF podpisanym adresem | Pobranie dokumentu w okresie ważności adresu. |
| Ponowne wywołanie tego samego URL po ponad 5 minutach | Odczyt z wygasłym podpisem odrzucony; nowe autoryzowane żądanie do API wydaje nowy URL. |
| Próba otwarcia PDF bez podpisu | Prywatny obiekt nie jest publicznie dostępny. |
| Ponowne wdrożenie aplikacji | Istniejące dokumenty, zdjęcia i PDF pozostają dostępne. |
