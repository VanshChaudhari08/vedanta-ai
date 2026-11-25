import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "vedanta.settings")
django.setup()

from django.contrib.auth import get_user_model
from vedanta.ai_engine import analyze_plant_leaf_image
from vedanta.models import DetectionSession, DetectionResult, Disease, PlantSpecies

User = get_user_model()


def test_ai_pipeline():
    print("==================================================")
    print(" Vedanta.ai - PyTorch AI & Bounding Box Test Suite")
    print("==================================================")

    # 1. Test image path
    sample_image = os.path.join(os.path.dirname(__file__), "static", "images", "bacterial_leaf_spot_demo.jpg")
    print(f"Sample Leaf Image: {sample_image}")

    # 2. Run PyTorch YOLO Inference & Image Annotation
    print("\nExecuting PyTorch 7-Model YOLO Ensemble Inference...")
    res = analyze_plant_leaf_image(sample_image)

    print("\n[SUCCESS] AI Inference Pipeline Completed!")
    print(f"  Diagnosed Condition : {res['disease_name']} ({res['scientific_name']})")
    print(f"  Confidence Score    : {res['confidence_score']}%")
    print(f"  Severity Rating     : {res['severity']}")
    print(f"  Detecting Model     : {res.get('detecting_model', 'N/A')}")
    print(f"  Affected Area       : {res['affected_percentage']}%")
    print(f"  Annotated Image URL : {res['annotated_image_path']}")
    print(f"  Bounding Boxes Count: {len(res['bounding_boxes'])}")

    # 3. Verify PostgreSQL DB Records Creation
    from vedanta.models import AIModel
    user_obj = User.objects.first()
    session = DetectionSession.objects.create(
        user=user_obj,
        input_type="Image",
        image_path=res["annotated_image_path"],
        status="Completed"
    )

    species, _ = PlantSpecies.objects.get_or_create(common_name=res.get("species", "Crop"))
    disease, _ = Disease.objects.get_or_create(
        species=species,
        disease_name=res["disease_name"],
        defaults={"scientific_name": res["scientific_name"]}
    )

    detecting_model_name = res.get("detecting_model")
    ai_model_obj = AIModel.objects.filter(model_name__icontains=detecting_model_name).first() if detecting_model_name else None

    result = DetectionResult.objects.create(
        session=session,
        disease=disease,
        model=ai_model_obj,
        confidence_score=res["confidence_score"],
        affected_percentage=res["affected_percentage"]
    )

    print("\n[SUCCESS] PostgreSQL Database Records Saved!")
    print(f"  Session ID in DB : #{session.id}")
    print(f"  Result ID in DB  : #{result.id}")
    print(f"  Model in DB      : {result.model.model_name if result.model else 'None'}")
    print(f"  Disease ID in DB : #{disease.id}")

    print("\n==================================================")
    print(" PYTORCH YOLO & ANNOTATED IMAGE TEST PASSED 100%! ")
    print("==================================================")


if __name__ == "__main__":
    test_ai_pipeline()
