class ConfigManager:
    def __init__(self):
        self.current_mode = 'LOCAL'
        self.modes = {
            'LOCAL': {'cost': 0, 'api_calls': 'Unlimited', 'features': ['Backtesting', 'Paper Trading']},
            'HYBRID': {'cost': 10, 'api_calls': 1000, 'features': ['Real-time Data', 'Limited Live Trading']},
            'CLOUD': {'cost': 25, 'api_calls': 'Unlimited', 'features': ['Full Live Trading', 'Real-time Analytics']}
        }
    
    def set_mode(self, mode):
        if mode in self.modes:
            self.current_mode = mode
            return True
        return False
    
    def get_all_modes(self):
        return self.modes
    
    def get_settings(self):
        return {'mode': self.current_mode, 'details': self.modes[self.current_mode]}
