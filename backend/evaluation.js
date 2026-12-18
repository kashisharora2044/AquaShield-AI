{
  "n_test": 539,
  "test_years": "2001-2015",
  "test_class_share": {
    "Low": 0.627,
    "Medium": 0.228,
    "High": 0.145
  },
  "majority_baseline_accuracy": 0.627,
  "stages": {
    "1": {
      "months": [
        "JUN"
      ],
      "class_weight": "balanced",
      "model": {
        "accuracy": 0.527,
        "macro_f1": 0.432,
        "high_recall": 0.577,
        "confusion": [
          [
            215,
            56,
            67
          ],
          [
            60,
            24,
            39
          ],
          [
            20,
            13,
            45
          ]
        ]
      },
      "average_anomaly_rule": {
        "accuracy": 0.549,
        "macro_f1": 0.456,
        "high_recall": 0.449,
        "confusion": [
          [
            228,
            74,
            36
          ],
          [
            68,
            33,
            22
          ],
          [
            27,
            16,
            35
          ]
        ]
      }
    },
    "2": {
      "months": [
        "JUN",
        "JUL"
      ],
      "class_weight": "balanced",
      "model": {
        "accuracy": 0.67,
        "macro_f1": 0.586,
        "high_recall": 0.705,
        "confusion": [
          [
            262,
            57,
            19
          ],
          [
            43,
            44,
            36
          ],
          [
            7,
            16,
            55
          ]
        ]
      },
      "average_anomaly_rule": {
        "accuracy": 0.677,
        "macro_f1": 0.571,
        "high_recall": 0.41,
        "confusion": [
          [
            280,
            54,
            4
          ],
          [
            55,
            53,
            15
          ],
          [
            9,
            37,
            32
          ]
        ]
      }
    },
    "3": {
      "months": [
        "JUN",
        "JUL",
        "AUG"
      ],
      "class_weight": "none",
      "model": {
        "accuracy": 0.792,
        "macro_f1": 0.723,
        "high_recall": 0.603,
        "confusion": [
          [
            304,
            34,
            0
          ],
          [
            37,
            76,
            10
          ],
          [
            3,
            28,
            47
          ]
        ]
      },
      "average_anomaly_rule": {
        "accuracy": 0.751,
        "macro_f1": 0.653,
        "high_recall": 0.359,
        "confusion": [
          [
            290,
            48,
            0
          ],
          [
            33,
            87,
            3
          ],
          [
            3,
            47,
            28
          ]
        ]
      }
    }
  }
}
