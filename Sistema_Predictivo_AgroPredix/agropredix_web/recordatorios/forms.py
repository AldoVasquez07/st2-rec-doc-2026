from django import forms
from usuarios.forms import EstiloBootstrapMixin
from .models import PreferenciaRecordatorio


class PreferenciasForm(EstiloBootstrapMixin, forms.ModelForm):
    class Meta:
        model = PreferenciaRecordatorio
        fields = ['canal', 'avisar_siembra', 'avisar_cosecha', 'dias_antes']
        