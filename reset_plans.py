#!/usr/bin/env python3
"""
Script to reset payment plans with new pricing structure
"""

import sys
import os

# Add the project root to the Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app
from database import db
from modules.payments.models import PaymentPlan

def reset_payment_plans():
    """Reset payment plans with new pricing"""

    app = create_app()

    with app.app_context():
        try:
            # Delete existing plans
            print("Deleting existing payment plans...")
            PaymentPlan.query.delete()

            # Create new plans with updated pricing
            print("Creating new payment plans...")

            new_plans = [
                {
                    'name': 'Standard',
                    'description': 'Perfect for a single project',
                    'credits': 1,
                    'price': 20000,  # ₵200.00 in kobo
                    'bonus_credits': 0,
                    'discount_percentage': 0,
                    'is_popular': False,
                    'sort_order': 1
                },
                {
                    'name': 'Premium',
                    'description': 'Best value for multiple projects - Save ₵100.00!',
                    'credits': 3,
                    'price': 50000,  # ₵500.00 in kobo (saves ₵100 vs individual)
                    'bonus_credits': 0,
                    'discount_percentage': 17,  # Roughly 17% off
                    'is_popular': True,
                    'sort_order': 2
                },
                {
                    'name': 'Professional',
                    'description': 'Maximum savings for serious students - Save ₵300.00!',
                    'credits': 6,
                    'price': 90000,  # ₵900.00 in kobo (saves ₵300 vs individual)
                    'bonus_credits': 0,
                    'discount_percentage': 25,  # 25% off
                    'is_popular': False,
                    'sort_order': 3
                }
            ]

            # Add plans to database
            for plan_data in new_plans:
                plan = PaymentPlan(**plan_data)
                db.session.add(plan)
                print(f"  ✓ Created {plan_data['name']} plan")

            # Commit changes
            db.session.commit()
            print("\n✅ Payment plans updated successfully!")

            # Display the new plans
            print("\n📋 New Payment Plans:")
            print("-" * 80)
            plans = PaymentPlan.get_active_plans()

            for plan in plans:
                individual_cost = plan.credits * 200  # 200 cedis per token
                savings = individual_cost - plan.get_price_in_cedis()
                savings_pct = plan.get_savings_percentage() if hasattr(plan, 'get_savings_percentage') else 0

                print(f"\n🏷️  {plan.name} Plan")
                print(f"   Tokens: {plan.credits}")
                print(f"   Price: ₵{plan.get_price_in_cedis():.0f}")
                print(f"   Per Token: ₵{plan.get_price_per_credit():.0f}")
                if savings > 0:
                    print(f"   💰 Savings: ₵{savings:.0f} ({savings_pct:.0f}% off)")
                print(f"   Popular: {'Yes' if plan.is_popular else 'No'}")

            print("\n" + "=" * 80)
            print("🎯 Pricing Summary:")
            print("   • Standard: 1 token for ₵200")
            print("   • Premium: 3 tokens for ₵500 (save ₵100)")
            print("   • Professional: 6 tokens for ₵900 (save ₵300)")

        except Exception as e:
            db.session.rollback()
            print(f"❌ Error updating payment plans: {str(e)}")
            return False

        return True

if __name__ == "__main__":
    print("🔄 Resetting Payment Plans with New Pricing...")
    print("=" * 50)

    success = reset_payment_plans()

    if success:
        print("\n🎉 All done! Payment plans have been updated.")
        print("💡 You can now test the new pricing in the application.")
    else:
        print("\n💥 Failed to update payment plans. Check the error above.")
        sys.exit(1)
