from django import forms
from .models import Feedback

class FeedbackForm(forms.ModelForm):
    session_id=forms.ModelChoiceField(queryset=None)
    class Meta:
        model=Feedback
        fields=('rating','topic','comments','is_accurate')
    def __init__(self,*args,sessions,**kwargs):
        super().__init__(*args,**kwargs)
        if not self.is_bound:
            self.initial.update(rating=None,topic='',is_accurate=False)
        self.fields['session_id'].queryset=sessions
        self.fields['rating']=forms.IntegerField(min_value=1,max_value=5)
        self.fields['comments']=forms.CharField(max_length=5000)
