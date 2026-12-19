from rest_framework import serializers
from .models import Company


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = [
            "id",
            "name",
            "slug",
            "isin",
            "country",
            "sector",
            "industry",
            "description",
            "website",
            "headquarters",
            "employees",
            "founded_year",
            "reporting_currency",
        ]
