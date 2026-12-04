from django.db import models


class Customer(models.Model):
    id = models.BigAutoField(primary_key=True)
    display_name = models.CharField(max_length=120, null=False)
    nickname = models.CharField(max_length=80, null=True)

    class Meta:
        db_table = "customer_records"


class Order(models.Model):
    id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(
        Customer, on_delete=models.CASCADE, related_name="orders", null=False
    )
    reference = models.CharField(max_length=40, null=False)

    class Meta:
        db_table = "orders"
