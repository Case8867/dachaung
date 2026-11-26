const meeting = require('../../utils/meeting');
Component({
  properties: { value: { type: Object, value: { type: '', detail: '' } }, disabled: Boolean },
  data: { options: meeting.options },
  methods: {
    choose(e) { this.triggerEvent('change', { value: { type: e.detail.value, detail: '' } }); },
    input(e) { this.triggerEvent('change', { value: { type: this.properties.value.type, detail: e.detail.value } }); },
  },
});
