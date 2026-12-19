from django.db import models


class Company(models.Model):
    """Canonical corporate entity shared across multiple exchange listings (e.g., NSE & BSE)."""

    name = models.CharField(max_length=255, db_index=True)
    slug = models.SlugField(max_length=120, unique=True)
    isin = models.CharField(max_length=20, blank=True, db_index=True)
    country = models.CharField(max_length=40, default="India")
    sector = models.CharField(max_length=120, db_index=True)
    industry = models.CharField(max_length=160, blank=True)
    description = models.TextField(blank=True)
    website = models.URLField(blank=True)
    headquarters = models.CharField(max_length=160, blank=True)
    employees = models.PositiveIntegerField(null=True, blank=True)
    founded_year = models.PositiveIntegerField(null=True, blank=True)
    reporting_currency = models.CharField(max_length=3, default="INR")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Companies"

    def __str__(self) -> str:
        return f"{self.name} ({self.country})"
