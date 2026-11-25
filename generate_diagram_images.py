import os
import urllib.request
import base64
import time

OUTPUT_DIR = r"d:\vedanta.ai\diagrams"
os.makedirs(OUTPUT_DIR, exist_ok=True)

DIAGRAMS = {
    "user_use_case_diagram.png": """graph LR
    subgraph Actors
        User[User / Farmer]
        AIEngine[AI Detection Engine]
    end

    subgraph User_Module[User Module]
        UC1[Register / Login Account]
        UC2[Manage Profile and Password]
        UC3[Upload Plant Image or Video]
        UC4[Run Plant Disease Detection]
        UC5[View Diagnostic Results and Confidence]
        UC6[Download A4 PDF Diagnostic Report]
        UC7[View Detection Scan History]
        UC8[Submit AI Prediction Feedback]
        UC9[Configure User Settings and Notifications]
        
        UC10[Image Preprocessing]
        UC11[Model Inference and Classification]
        UC12[Treatment Recommendation Search]
    end

    User --> UC1
    User --> UC2
    User --> UC3
    User --> UC5
    User --> UC6
    User --> UC7
    User --> UC8
    User --> UC9

    UC3 -.->|include| UC4
    UC4 -.->|include| UC10
    UC4 -.->|include| UC11
    UC11 -.->|include| UC12
    UC5 -.->|extend| UC6
    UC5 -.->|extend| UC8

    AIEngine --> UC10
    AIEngine --> UC11
    AIEngine --> UC12
""",

    "admin_use_case_diagram.png": """graph LR
    subgraph Actors
        Admin[System Administrator]
    end

    subgraph Admin_Module[Admin Module]
        UC_A1[Admin Authentication and Secure Login]
        UC_A2[View System Dashboard Analytics]
        UC_A3[View and Search Managed Users]
        UC_A4[Toggle Account Status]
        UC_A5[Delete User Account]
        UC_A6[Manage Plant Species and Disease Catalog]
        UC_A7[Manage Organic and Chemical Treatments]
        UC_A8[Monitor AI Models and Performance Metrics]
        UC_A9[Manage System Training Datasets]
        UC_A10[Review User Feedbacks and System Reports]
        UC_A11[System Notifications and Alerts]
        UC_A12[Manage Admin Profile and Security Settings]
    end

    Admin --> UC_A1
    Admin --> UC_A2
    Admin --> UC_A3
    Admin --> UC_A6
    Admin --> UC_A7
    Admin --> UC_A8
    Admin --> UC_A9
    Admin --> UC_A10
    Admin --> UC_A11
    Admin --> UC_A12

    UC_A3 -.->|extend| UC_A4
    UC_A3 -.->|extend| UC_A5
""",

    "user_activity_diagram.png": """graph TD
    Start([Start: User opens Vedanta.ai]) --> LoginCheck{Is Logged In?}
    LoginCheck -->|No| Auth[Enter Email & Password / Register]
    Auth --> Dashboard[User Dashboard /user/dashboard/]
    LoginCheck -->|Yes| Dashboard
    
    Dashboard --> ClickDetect[Click Detect Disease]
    ClickDetect --> Upload[Upload Leaf Image / Video]
    Upload --> CheckFormat{Valid Format & Size?}
    
    CheckFormat -->|No| AlertError[Show File Validation Error]
    AlertError --> Upload
    
    CheckFormat -->|Yes| Preprocess[Image Preprocessing & Resizing]
    Preprocess --> RunAI[Execute CNN / Vision Transformer Model]
    RunAI --> CheckScore{Confidence Score >= 70%?}
    
    CheckScore -->|No| LowConf[Display Low Confidence Warning]
    LowConf --> ReUploadPrompt[Prompt User for Clearer Leaf Photo]
    ReUploadPrompt --> Upload
    
    CheckScore -->|Yes| FetchData[Fetch Disease Details & Treatment Plan]
    FetchData --> SaveDB[Save Session & Result to Database]
    SaveDB --> ShowResult[Display Results Page /user/result/]
    
    ShowResult --> ActionChoice{Select User Action}
    ActionChoice -->|Download Report| GenPDF[Generate 2-Page A4 PDF]
    ActionChoice -->|Provide Feedback| FormFeedback[Submit Accuracy Feedback]
    ActionChoice -->|View History| HistoryPage[View Previous Scans /user/history/]
    
    GenPDF --> Finish([End Process])
    FormFeedback --> Finish
    HistoryPage --> Finish
""",

    "admin_activity_diagram.png": """graph TD
    Start([Start: Admin accesses /admin-login/]) --> AdminAuth[Authenticate Admin Credentials]
    AdminAuth --> AuthVal{Is Staff & Active?}
    
    AuthVal -->|No| Deny[Access Denied / 401 Unauthorized]
    AuthVal -->|Yes| AdminDash[Admin Dashboard /admin/dashboard/]
    
    AdminDash --> MenuSelect{Select Admin Action}
    
    MenuSelect -->|User Management| UserList[View Managed Users List]
    UserList --> UserAction{Select Moderation Action}
    UserAction -->|Toggle Status| ToggleUser[Update User Active State]
    UserAction -->|Delete User| DeleteUser[Remove User Account & Data]
    ToggleUser --> AdminDash
    DeleteUser --> AdminDash
    
    MenuSelect -->|Catalog Management| Catalog[Manage Plants & Diseases]
    Catalog --> EditCatalog[Add/Update Disease Symptoms & Treatments]
    EditCatalog --> AdminDash
    
    MenuSelect -->|Model & Performance| ModelPerf[Monitor AI Accuracy Metrics]
    ModelPerf --> CheckPerf{Performance Drop Detected?}
    CheckPerf -->|Yes| TriggerRetrain[Trigger Dataset Retraining Job]
    CheckPerf -->|No| AdminDash
    TriggerRetrain --> AdminDash
    
    MenuSelect -->|Reports & Feedback| ReviewFeedback[Review User Submissions]
    ReviewFeedback --> AdminDash
""",

    "full_project_er_diagram.png": """erDiagram
    USER ||--o{ DETECTION_SESSION : "initiates (1:N)"
    USER ||--o{ DIAGNOSTIC_REPORT : "downloads (1:N)"
    USER ||--o{ FEEDBACK : "submits (1:N)"
    USER ||--o{ SYSTEM_NOTIFICATION : "receives (1:N)"
    USER ||--o{ ADMIN_LOG : "triggers (1:N)"
    
    PLANT_SPECIES ||--o{ DISEASE : "susceptible_to (1:N)"
    DISEASE ||--o{ TREATMENT : "treated_by (1:N)"
    
    DETECTION_SESSION ||--|| DETECTION_RESULT : "produces (1:1)"
    DETECTION_RESULT }|--|| DISEASE : "identifies (N:1)"
    DETECTION_RESULT ||--o| DIAGNOSTIC_REPORT : "generates (1:1)"
    DETECTION_SESSION ||--o| FEEDBACK : "evaluates (1:1)"
    
    AI_MODEL ||--o{ DETECTION_RESULT : "analyzes (1:N)"
    DATASET ||--o{ AI_MODEL : "trains (1:N)"

    USER {
        int user_id PK
        string username
        string email
        string password_hash
        string first_name
        string last_name
        string region
        boolean is_staff
        boolean is_superuser
        boolean is_active
        datetime date_joined
        datetime last_login
    }

    PLANT_SPECIES {
        int species_id PK
        string common_name
        string scientific_name
        string category
        text description
        datetime created_at
    }

    DISEASE {
        int disease_id PK
        int species_id FK
        string disease_name
        string scientific_name
        text symptoms
        string severity_level
        datetime created_at
    }

    TREATMENT {
        int treatment_id PK
        int disease_id FK
        string title
        text chemical_treatment
        text organic_treatment
        text preventive_measures
        text application_guide
    }

    DETECTION_SESSION {
        int session_id PK
        int user_id FK
        string input_type
        string image_path
        string video_path
        string status
        datetime created_at
    }

    DETECTION_RESULT {
        int result_id PK
        int session_id FK
        int disease_id FK
        int model_id FK
        float confidence_score
        float affected_percentage
        text bounding_box_json
        datetime detected_at
    }

    DIAGNOSTIC_REPORT {
        int report_id PK
        int result_id FK
        int user_id FK
        string pdf_path
        datetime generated_at
        int download_count
    }

    FEEDBACK {
        int feedback_id PK
        int session_id FK
        int user_id FK
        int rating
        boolean is_accurate
        text comments
        datetime submitted_at
    }

    AI_MODEL {
        int model_id PK
        string model_name
        string version
        string architecture
        float accuracy_score
        boolean is_active
        datetime deployed_at
    }

    DATASET {
        int dataset_id PK
        string name
        int total_samples
        string storage_path
        datetime updated_at
    }

    SYSTEM_NOTIFICATION {
        int notification_id PK
        int user_id FK
        string title
        text message
        boolean is_read
        datetime created_at
    }

    ADMIN_LOG {
        int log_id PK
        int admin_user_id FK
        string action_type
        text details
        datetime timestamp
    }
""",

    "user_class_diagram.png": """classDiagram
    class UserLoginView {
        +user_login(request) HttpResponse
        +user_register(request) HttpResponse
        -_signed_user(request) Dict
    }

    class UserProfileView {
        +user_profile(request) HttpResponse
        +user_delete_account(request) HttpResponse
        +user_delete_information(request) HttpResponse
    }

    class UserDetectionView {
        +detect_page(request) HttpResponse
        +process_upload(request) HttpResponse
        +view_result(request) HttpResponse
        +history_view(request) HttpResponse
    }

    class DetectionService {
        +process_image(image_bytes) DetectionResultDTO
        +process_video(video_path) DetectionResultDTO
        -preprocess(frame) Tensor
        -run_model(tensor) InferenceResult
    }

    class ReportService {
        +generate_pdf(result_id) String
        -render_template(context) String
        -save_file(pdf_bytes) String
    }

    class UserFeedbackView {
        +submit_feedback(request) HttpResponse
    }

    class User {
        +int id
        +string email
        +string first_name
        +string last_name
        +string region
    }

    class DetectionSession {
        +int session_id
        +int user_id
        +string image_path
        +string status
    }

    class DetectionResult {
        +int result_id
        +float confidence
        +float affected_area
    }

    UserLoginView --> User : authenticates
    UserProfileView --> User : updates
    UserDetectionView --> DetectionService : delegates
    UserDetectionView --> ReportService : requests_pdf
    UserDetectionView --> DetectionSession : stores
    DetectionService --> DetectionResult : creates
    UserFeedbackView --> DetectionSession : rates
""",

    "admin_class_diagram.png": """classDiagram
    class AdminAuthView {
        +admin_login(request) HttpResponse
        -_ensure_demo_admin()
        +logout_view(request) HttpResponse
    }

    class AdminDashboardView {
        +admin_dashboard(request) HttpResponse
        +admin_notifications(request) HttpResponse
    }

    class AdminUserManagementView {
        +admin_users(request) HttpResponse
        +admin_user_toggle(user_id) HttpResponse
        +admin_user_delete(user_id) HttpResponse
    }

    class AdminCatalogView {
        +plants_view(request) HttpResponse
        +diseases_view(request) HttpResponse
        +treatments_view(request) HttpResponse
    }

    class AdminModelView {
        +models_view(request) HttpResponse
        +performance_view(request) HttpResponse
        +datasets_view(request) HttpResponse
    }

    class AdminProfileView {
        +admin_profile(request) HttpResponse
    }

    class User {
        +int id
        +string username
        +string email
        +boolean is_staff
        +boolean is_active
    }

    class PlantCatalog {
        +int species_id
        +string common_name
        +add_species()
        +update_disease()
    }

    class SystemMetrics {
        +float model_accuracy
        +int total_scans
        +int active_users
    }

    AdminAuthView --> User : validates_staff
    AdminUserManagementView --> User : toggles_or_deletes
    AdminCatalogView --> PlantCatalog : updates
    AdminDashboardView --> SystemMetrics : aggregates
    AdminModelView --> SystemMetrics : monitors
"""
}

def generate_images():
    print(f"Generating {len(DIAGRAMS)} UML diagram PNG images in {OUTPUT_DIR}...")
    for filename, code in DIAGRAMS.items():
        filepath = os.path.join(OUTPUT_DIR, filename)
        encoded = base64.b64encode(code.strip().encode('utf-8')).decode('utf-8')
        url = f"https://mermaid.ink/img/{encoded}"
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        
        try:
            with urllib.request.urlopen(req) as resp:
                data = resp.read()
                with open(filepath, 'wb') as f:
                    f.write(data)
                print(f"  [SUCCESS] Saved {filename} ({len(data)} bytes)")
        except Exception as e:
            print(f"  [ERROR] Failed to render {filename}: {e}")
        time.sleep(0.5)

if __name__ == "__main__":
    generate_images()
